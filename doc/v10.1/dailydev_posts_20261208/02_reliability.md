---
title: "Our Windows supervisor died silently every 72 hours - here is the postmortem"
tags: [windows, reliability, ops, scheduled-tasks, postmortem]
status: draft-ready
---

# Our Windows supervisor died silently every 72 hours

For a week we had a mystery: a long-running local AI gateway would stop training, but there was no crash, no WER entry, no fatal log. The gateway process was still alive; the supervisor that drives the training loop had simply vanished.

## Root cause

The supervisor runs as a Windows Scheduled Task. The task had never been configured, so it inherited the default **`ExecutionTimeLimit = PT72H`** and `RestartCount = 0`.

- run started: 2026-11-27 14:12:12
- 72 h deadline: 2026-11-30 14:12:12
- last work beat: 14:12:18 (round 7874)
- task-engine result for that run: **`0x41306` = `SCHED_S_TASK_TERMINATED`**

Task Scheduler kills a timed-out task with `TerminateProcess`: no WER, no event log, no exit handler. The TaskScheduler/Operational log was disabled, so even the kill record was never written.

## Why a watchdog alone did not help

We already had a watchdog checking a heartbeat file every minute. But the heartbeat was published by the same thread that ran the MMLU evaluation:

```powershell
$out = & $pythonExe $mmluScript --n $testItems 2>&1 | Out-String
```

That call is synchronous and unbounded. Over the whole log, **672 of 3,787 MMLU phases (17.7%) took more than 120 s, max 554 s** - so the watchdog killed a healthy supervisor during a long evaluation and reset training. It happened twice before we understood it.

## The fix, in three layers

1. **Task settings**: `ExecutionTimeLimit=PT0S`, restart on failure (3 tries / 1 min), `StartWhenAvailable`, TaskScheduler log enabled.
2. **Supervisor**: top-level trap with distinct exit codes, exception stack to a separate error log, a **background heartbeat writer every 5 s**, and a bounded MMLU call (900 s hard cap, beats while the child runs).
3. **Watchdog**: phase-aware tolerance - 120 s for idle/health, 900 s for mmlu/train/eval/busy - plus a "recent progress" veto so a blocked log never triggers a restart when work is clearly advancing.

Isolation tests (22/22): a 300 s real block keeps the heartbeat at <=5 s and the watchdog reports healthy; a truly wedged process still restarts; a 600 s MMLU gap does not restart; the exact incident shape (mmlu, 137 s) is healthy.

Stability after the fix: 3 h, 12 h and 30 h continuous windows with zero crashes, and the gateway has now been up for **170+ hours** across the release.

The lesson: on Windows, "my process disappeared and nothing logged it" should make you check the Scheduled Task settings before you check the code.
