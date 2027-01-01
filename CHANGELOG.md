# Changelog

## 0.2.0 · 2027-01-01

maxbrrr now measures how many coding tasks a deployment solves per elapsed hour at C1, C2 and C4. Each result separates first-pass correctness, recovery after one revision and service availability.

### Running benchmarks

- Use the Go controller through `./brrr qualify`, `./brrr run` and `./brrr report`. Offline qualification exercises the real scheduler with simulated endpoints.
- Start with a 30-minute screen. The standard panel runs six tasks across three seeds and three widths, with a six-hour ceiling. Use five seeds for confirmation or separate capability and extended panels for harder work. A deadline can leave incomplete coverage.
- Run two operator-managed local deployments together, each with four isolated grading lanes on Lima. Rotate the assignment, verify actual overlap and compare solo against simultaneous controls.
- Use pinned OpenRouter routes for Qwen4 low or high and Mistral 5 Nano at default reasoning. Provider switches are explicit. The Nano contributor route permits collection. The ZDR command keeps it disabled.

### Grading and evidence

- Twelve Go and SQLite exercises cover parsing, replay and repair, optimization, state transitions, queries and other coding tasks. The standard panel replaces browser screenshots with executable checks.
- Require the same answer to pass primary and separate holdout tests. Report strict bare-source delivery alongside accepted fenced submissions. Preserve compiler, execution, format, timeout and infrastructure outcomes.
- Give eligible standard misses one fixed review prompt with their previous answer. Report the added time and recovered tasks separately.
- Retain private requests, responses, grader receipts and interrupted runs. Verify reports offline, bind controls explicitly and replay affected submissions when grading changes.
- Retry HTTP 429 coding requests with identical inputs. A separate opt-in mode also covers interrupted streams with no visible answer or reported usage. Preserve rejections and actual occupancy, exclude rejected calls from model-quality counts and keep supplemental timings separate.

### Migration and known limits

- Select fresh 0.2 baselines. Earlier results remain useful for historical comparisons. The frozen Python evaluator remains available at `v0.1.0`. Use the recorded revision for exact replay. The project version changed the lockfile digest used by legacy repair fixtures.
- Hardware rankings require a passing calibration and matching live control. One eight-lane SQLite calibration measured 19.9% slowdown against a 15% threshold. Use those timings only for exploration.
- Hosted and paired runs have separate protocols. Provider precision labels and seed handling are unverified. Reasoning can exhaust a short speed probe before any visible answer.
