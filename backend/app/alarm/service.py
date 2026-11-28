"""Alarm service (PLN-09): wires the Alarm Engine (ARC-003) into the running app.

``install_alarm_service(app)`` is called once in ``create_app()`` and

1. creates the :class:`~app.alarm.lifecycle.AlarmManager` (engine + life
   cycle), the encrypted :class:`~app.storage.alarm_store.AlarmStore` and an
   :class:`AlarmBroadcaster` for the WebSocket clients;
2. sets the hooks of A6.5: ``app.state.alarm_sink`` (every valid reading from
   Ingestion & Validation) and ``app.state.on_device_paired`` (REQ-003);
3. wraps the app lifespan: at start-up it reloads open alarms and threshold
   overrides (REQ-024) and registers every paired patient for data-loss
   detection; then it runs the **1 Hz tick** (``check_data_loss`` and
   ``check_escalation``) as a background task;
4. registers the routers of A6.3: alarms, acknowledgement, thresholds,
   ``WS /ws/alarms`` (``app.alarm.router``) and ``GET /hazards``
   (``app.hazard.router``).

Time: data loss and escalation are measured with the **server clock**
(``self.clock``), not with the device timestamps. A device whose clock is
wrong therefore cannot cause false or missed data-loss alarms. Tests replace
``clock`` and call :meth:`AlarmService.tick` with an explicit ``now``; they
never sleep.

Thread safety: readings arrive in FastAPI's thread pool and the tick runs in
another thread, so all engine and store access is serialised with one lock.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import datetime

from fastapi import FastAPI

from app.alarm.lifecycle import Alarm, AlarmManager, AlarmNotActive, AlarmNotFound
from app.alarm.models import AlarmKind, AlarmState, Thresholds, VitalReading
from app.hazard.log import HazardEventType, HazardLog
from app.models import utc_now
from app.storage.alarm_store import AlarmStore
from app.storage.repository import Repository, StoredReading

logger = logging.getLogger("meditrace.alarm")

TICK_SECONDS = 1.0
"""Period of the data-loss / escalation check (REQ-003 needs at least 1 Hz)."""

Listener = Callable[[dict], None]


class AlarmBroadcaster:
    """Fans out WebSocket messages; ``publish`` is safe to call from any thread."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queues: set[asyncio.Queue] = set()
        self._listeners: list[Listener] = []
        self._lock = threading.Lock()

    def bind(self, loop: asyncio.AbstractEventLoop | None) -> None:
        """Set (or clear) the event loop that owns the WebSocket queues."""
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        """New queue for one WebSocket connection (call inside the event loop)."""
        queue: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        """Remove a queue when its connection closes."""
        with self._lock:
            self._queues.discard(queue)

    def add_listener(self, listener: Listener) -> None:
        """Synchronous listener (used by tests and future integrations)."""
        self._listeners.append(listener)

    def publish(self, message: dict) -> None:
        """Send ``message`` to every listener and WebSocket queue."""
        for listener in list(self._listeners):
            listener(message)
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        with self._lock:
            queues = list(self._queues)
        for queue in queues:
            loop.call_soon_threadsafe(queue.put_nowait, message)


class AlarmService:
    """Engine + life cycle + store + hazard log + broadcaster behind one lock."""

    def __init__(self, database, cipher, index_key: bytes, manager: AlarmManager | None = None) -> None:  # noqa: ANN001
        self.manager = manager or AlarmManager()
        self.store = AlarmStore(database, cipher)
        self.broadcaster = AlarmBroadcaster()
        self.clock: Callable[[], datetime] = utc_now
        self.tick_interval: float | None = TICK_SECONDS
        self._database = database
        self._cipher = cipher
        self._index_key = index_key
        self._devices: dict[str, str] = {}  # patient_id -> device_id (hazard log entries)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Start-up
    # ------------------------------------------------------------------

    # Implements REQ-024, REQ-003
    # Controls RISK-001, RISK-005
    def start(self) -> None:
        """Reload thresholds and open alarms; register every paired patient."""
        now = self.clock()
        with self._lock:
            for patient_id, thresholds in self.store.load_thresholds().items():
                self.manager.engine.set_thresholds(patient_id, thresholds)
            for patient_id, device_id in self.store.paired_patients():
                self._devices[patient_id] = device_id
                self.manager.register_patient(patient_id, now)
            open_alarms = self.store.load_open()
            self.manager.restore(open_alarms, now)
        if open_alarms:
            logger.info("reloaded %d open alarm(s) after start-up", len(open_alarms))

    # ------------------------------------------------------------------
    # Hooks (A6.5)
    # ------------------------------------------------------------------

    # Implements REQ-015, REQ-005, REQ-002, REQ-012
    # Controls RISK-005, RISK-009, RISK-002
    def on_reading(self, stored: StoredReading) -> None:
        """``app.state.alarm_sink``: evaluate one valid, stored reading."""
        now = self.clock()
        reading = VitalReading(
            patient_id=stored.patient_id,
            device_id=stored.device_id,
            timestamp=stored.timestamp,
            hr=stored.hr,
            sys_bp=stored.sys_bp,
            dia_bp=stored.dia_bp,
            spo2=stored.spo2,
        )
        with self._lock:
            self._devices[stored.patient_id] = stored.device_id
            outcome = self.manager.process(reading, now)
            self.store.save(outcome.changed)
            artefacts = [e for e in outcome.events if e.kind is AlarmKind.ARTEFACT_SUSPECTED]
            self._record_hazards(
                [
                    (
                        HazardEventType.ARTEFACT_SUSPECTED,
                        stored.patient_id,
                        stored.device_id,
                        f"RCM-002b rate-of-change limit exceeded for {e.vital.value}; reading {stored.id}",
                        now,  # server clock, like the ingestion hazard events
                    )
                    for e in artefacts
                ]
            )
        self._broadcast(outcome.changed)

    # Implements REQ-003
    # Controls RISK-001
    def on_device_paired(self, patient_id: str, device_id: str) -> None:
        """``app.state.on_device_paired``: data-loss monitoring from the pairing on."""
        with self._lock:
            self._devices[patient_id] = device_id
            self.manager.register_patient(patient_id, self.clock())

    # ------------------------------------------------------------------
    # 1 Hz tick
    # ------------------------------------------------------------------

    # Implements REQ-003, REQ-025, REQ-012
    # Controls RISK-001, RISK-005
    def tick(self, now: datetime | None = None) -> list[Alarm]:
        """Data-loss and escalation check; returns the new or changed alarms."""
        now = now or self.clock()
        with self._lock:
            lost = self.manager.check_data_loss(now)
            escalated = self.manager.check_escalation(now)
            changed = lost + escalated
            self.store.save(changed)
            self._record_hazards(
                [
                    (
                        HazardEventType.DATA_LOSS,
                        alarm.patient_id,
                        self._devices.get(alarm.patient_id),
                        f"RCM-001 no valid reading for >= 10 s; alarm {alarm.id}",
                        now,
                    )
                    for alarm in lost
                ]
            )
        if escalated:
            logger.warning("escalated %d unacknowledged HIGH alarm(s) (REQ-025)", len(escalated))
        self._broadcast(changed)
        return changed

    # ------------------------------------------------------------------
    # Used by the API (Sprint 3, B2.3)
    # ------------------------------------------------------------------

    # Implements REQ-007
    # Controls RISK-005
    def acknowledge(self, alarm_id: str, user: str, now: datetime | None = None) -> Alarm:
        """Acknowledge an ACTIVE alarm (404 / 409 cases raise, see lifecycle)."""
        now = now or self.clock()
        with self._lock:
            try:
                alarm = self.manager.acknowledge(alarm_id, user, now)
            except AlarmNotFound:
                stored = self.store.get(alarm_id)
                if stored is not None:  # known but already resolved
                    raise AlarmNotActive(f"alarm {alarm_id} is {stored.state.value}") from None
                raise
            self.store.save([alarm])
        self._broadcast([alarm])
        return alarm

    def list_alarms(
        self, state: AlarmState | None = None, patient_id: str | None = None, limit: int | None = None
    ) -> list[Alarm]:
        """Stored alarms in display order (GET /alarms)."""
        with self._lock:
            return self.store.list(state=state, patient_id=patient_id, limit=limit)

    def snapshot(self) -> list[dict]:
        """Open alarms as contract dicts (first WebSocket message)."""
        with self._lock:
            return [alarm.to_dict() for alarm in self.manager.open_alarms()]

    def thresholds_for(self, patient_id: str) -> Thresholds:
        """Effective thresholds of a patient (override or defaults)."""
        with self._lock:
            return self.manager.engine.thresholds_for(patient_id)

    def set_thresholds(self, patient_id: str, thresholds: Thresholds) -> None:
        """Store and apply a threshold override (Doctor-only check is in the API, REQ-006)."""
        with self._lock:
            self.store.save_thresholds(patient_id, thresholds)
            self.manager.engine.set_thresholds(patient_id, thresholds)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _record_hazards(self, entries: list[tuple]) -> None:
        """Write hazard events through ARC-004 / ARC-007 (details carry no vital values)."""
        if not entries:
            return
        session = self._database.session()
        try:
            hazard_log = HazardLog(Repository(session, self._cipher, self._index_key))
            for event_type, patient_id, device_id, detail, timestamp in entries:
                hazard_log.record(
                    event_type,
                    patient_id=patient_id,
                    device_id=device_id,
                    detail=detail,
                    timestamp=timestamp,
                )
            session.commit()
        finally:
            session.close()

    def _broadcast(self, alarms: list[Alarm]) -> None:
        for alarm in alarms:
            self.broadcaster.publish({"type": "alarm", "alarm": alarm.to_dict()})


async def _run_ticker(service: AlarmService) -> None:
    """Background task: one tick per ``tick_interval``; errors are logged, never fatal."""
    while True:
        await asyncio.sleep(service.tick_interval)
        try:
            await asyncio.to_thread(service.tick)
        except Exception:  # REQ-024: the scheduler must survive a failing tick
            logger.exception("alarm tick failed")


def install_alarm_service(app: FastAPI, sink_override: Callable | None = None) -> AlarmService:
    """Create the alarm service and hook it into ``app`` (A6.5).

    ``sink_override``: a test that passes its own ``alarm_sink`` to
    ``create_app`` keeps it (the ingestion tests do), the service is still
    installed for the other hooks.
    """
    service = AlarmService(app.state.database, app.state.cipher, app.state.settings.index_key)
    app.state.alarm_service = service
    if sink_override is None:
        app.state.alarm_sink = service.on_reading
    app.state.on_device_paired = service.on_device_paired

    inner_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(inner_app: FastAPI) -> AsyncIterator:
        async with inner_lifespan(inner_app) as state:  # creates the tables first
            service.start()
            service.broadcaster.bind(asyncio.get_running_loop())
            ticker = asyncio.create_task(_run_ticker(service)) if service.tick_interval else None
            try:
                yield state
            finally:
                if ticker is not None:
                    ticker.cancel()
                    with suppress(asyncio.CancelledError):
                        await ticker
                service.broadcaster.bind(None)

    app.router.lifespan_context = lifespan

    # Routers of A6.3 (imported here: they depend on ARC-005 / ARC-006).
    from app.alarm.router import router as alarm_router
    from app.hazard.router import router as hazard_router

    app.include_router(alarm_router)
    app.include_router(hazard_router)
    return service
