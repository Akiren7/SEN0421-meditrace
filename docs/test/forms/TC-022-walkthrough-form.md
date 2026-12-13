# TC-022 usability walkthrough — form (REQ-022)

**Acceptance criterion (SRS v2.1, REQ-022):** acknowledgement of a HIGH alarm in **≤ 2 clicks and ≤ 5 s**.
**Moderator:** Mert Eser. **Participants:** Barış Bağbekleyen, Ege Arıcan, Bahadır Duran. They did not build the dashboard, but they know the project. **They are not clinical users. This is a limitation of the test.**
**Result record:** after the sessions, copy the filled tables into `docs/test/results/TC-022-usability-walkthrough.md` (front matter A5, `level: manual`). Use the real values, including any task that failed.

## Setup (moderator)

1. Start the stack: `powershell -ExecutionPolicy Bypass -File tools/demo/run_demo.ps1`, or the A7 commands with `--patients 10 --scenario normal`.
2. Start a screen recording (Snipping Tool) so clicks and times can be checked afterwards. Write down the laptop and browser.
3. Log the participant in as `nurse` (`dev-demo`). The participant does not see the code.
4. **One-minute introduction, the same for everybody.** Say: "This is the central monitor of a ward. When a HIGH alarm comes, acknowledge it. That's all you need to know." Do not show the buttons.

## Tasks (5 per participant, no help after the introduction)

The moderator navigates to the start screen, then raises the alarm with `python tools/demo/trigger_high.py <n>`. Timing starts when the red banner appears (`t0`) and stops when the alarm shows as acknowledged (`t1`). Count every click on the page, including wrong ones.

| Task | Start screen | Patient (n) |
| ---- | ------------ | ----------- |
| T1 | Ward overview | 2 |
| T2 | Patient detail of another patient (e.g. patient 5) | 3 |
| T3 | Alarms screen | 4 |
| T4 | Ward overview, while another HIGH alarm is already active (raise patient 6 first, do not acknowledge it) | 7 |
| T5 | Patient detail of the alarming patient | 8 |

After T4, acknowledge patient 6's alarm yourself so the next task starts clean.

## Record per participant

Participant: ______________ Date/time: ______________ Recording file: ______________

| Task | Clicks | Seconds (t1 − t0) | ≤ 2 clicks? | ≤ 5 s? | Errors / hesitation (what happened) |
| ---- | ------ | ----------------- | ----------- | ------ | ----------------------------------- |
| T1 | | | | | |
| T2 | | | | | |
| T3 | | | | | |
| T4 | | | | | |
| T5 | | | | | |

Questions after the tasks (write down the participant's own words):
1. Was it clear which patient the alarm belonged to?
2. Was it clear that the Confirm step was needed, and why?
3. Was anything confusing or too slow?
4. Did the sound help or disturb you?

## Verdict rule

PASS only if **every** task of every participant (15 acknowledgements) is ≤ 2 clicks and ≤ 5 s. Otherwise record FAIL with the real values and the reason, e.g. "T2, Bahadır: 3 clicks, opened the alarms screen first". A documented FAIL is acceptable.
