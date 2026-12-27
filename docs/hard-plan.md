# Repository hard and paired runner plan

- [x] Preserve the original four-task protocol. Review proposals for six Python and six Go tasks.
- [x] Build the new issues, reference solutions, independent checks and incomplete-solution controls.
- [x] Score newly written tests on the original, submitted and reference trees in isolated jobs.
- [x] Enable concurrent Mac-controlled runs against two distinct LAN machines with matching inputs.
- [x] Review task contracts, sandbox and timing boundaries, score evidence and runner failures.
- [x] Calibrate all jobs offline, verify the integration and merge to main.

Keep this suite separate from existing baselines. Its strict result requires both correct behavior and usable regression tests. Measure grader time separately. No model or GPU is needed for calibration.

[Python issues](hard-python.md) · [Go issues](hard-go.md) · [Scoring and failure review](operations.md#hard-repository-workloads) · [Paired workflow](paired.md)

## Verification record

The task authors cross-reviewed the two collections. Separate reviews covered failure evidence, grader isolation, the controller and timing. Review changes included rejecting skipped subtests, suppressing timing comparisons across solo and paired workloads, and distinguishing equivalent numeric representations in occupancy checks.

Offline calibration exercises 131 behavioral checks. The untouched tree must preserve controls and miss the requested behaviors. A reference implementation with a regression test must pass. A deliberately incomplete solution must miss its designated edge case while retaining controls.

A Mac integration exercise used the real Lima guest, two systemd jobs and Pi with simulated HTTP replies. Both jobs received the same saved single-task inputs and overlapped for 2.4 seconds. The simulated replies intentionally made no edits. Both failures were collected separately and the comparison identified missing implementation, missing tests and the missed behavioral checks. This verifies the control flow. Live model difficulty and performance on the physical hosts remain unmeasured.

The final Linux suite passed 597 tests. One optional NInfer check was skipped because its pinned checkout was absent. Ruff, formatting and type checks passed.
