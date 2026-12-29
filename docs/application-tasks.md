# Application tasks

The six tasks test whether a model can turn a precise product brief into a working offline `index.html`. The same briefs and browser checks apply to single replies and agent workspaces. Each brief specifies the visible controls, DOM identifiers, starting data and synchronous behavior. The page must fit a 1280 × 800 viewport. Only the brief goes to the model.

| Task | Behavior exercised | Defect injected during calibration |
| --- | --- | --- |
| `app-ledger` | Clean edited CSV, account for duplicates, sum signed cents and redraw proportional bars around zero | Bar widths collapse to zero |
| `app-warehouse` | Route around shelves, cancel plans on manual movement and deliver batches in FIFO order | Load the newest batch first |
| `app-scheduler` | Relabel a year boundary in fractional time zones, drag jobs, enforce precedence and undo accepted moves | Allow welding after packing |
| `app-physics` | Advance gravity and damped collisions with adjustable controls and compare against an independent Python calculation | Clamp a wall impact and discard overshoot |
| `app-network` | Edit weighted SVG edges, recompute shortest paths with tie breaking and restore JSON atomically | Keep the first discovered route |
| `app-illustration` | Compose a railway scene with specified SVG geometry, foreground layering and day/night controls | Raise one wheel off the rail |

## Live grading and output budgets

The v1 briefs and interaction modes now use the `application-v2` grader. It records `outcomes.strict_status` for the first browser sequence and preserves any changed checks as `outcomes.strict_<check>`. The ordinary status and checks describe the selected sequence. Count labels and wheel spokes are checked using the rules in the offline review below. For an ambiguous graph or warehouse interaction, a fresh alternate sequence must pass completely twice. `outcomes.interaction` identifies such a success. Missing submission checks cannot be recovered by a second browser sequence. Grader time includes every render. The JPEG hashes refer to the selected sequence. Unstable results remain grader errors. Earlier v1 runs keep their original scores and private replay bundles.

Both modes use the shared quality allowance by default. For legacy `application-single --original` experiments, `--limit` covers reasoning and the final HTML together. When a local endpoint accepts `thinking_budget_tokens`, use `--thinking-budget` to hold reasoning fixed while increasing total output space. Choose a positive value below the total cap and supply matching operator evidence for a reviewed launch. The option requires an explicit reasoning effort and applies only to the six scored one-shot requests. Omission retains the engine policy. The requested cap does not prove that the engine honored it. Check response usage, closure markers and engine logs where available. Other suites and OpenRouter reject this option.

```sh
uv run --frozen brrr run application-single --original --limit 32768 --thinking-budget 12288 --seed 101 --timeout 600 --runner lima --target spark -p PROFILE --evidence .local/spark/evidence.toml
```

A budget change starts a new series. Replay preserves both limits. When comparing two budgets, verify the saved prompt bytes and matched seed for each case. Use the same scoring rules for both sets and report generation and validation time separately.

## Reading failures

Read the ordered checks from the first failure onward. A `control_` check verifies baseline UI or reset behavior. A `challenge_` check exercises a specific requirement. All 42 task checks have short descriptions in `src/maxbrrr/app_cases.py`. Each page keeps state between checks, so a failed move can explain several later failures. Count passing tasks when comparing models. Use individual failures to diagnose them.

The browser also checks for console errors, external requests and unexpected frames. Inspect the private before and after screenshots for context. The last check can return the page to its initial state, so identical screenshots do not prove that interactions failed. A renderer error or missing browser evidence leaves behavior unverified.

The checks sample rendered bounds, computed styles, SVG geometry, hit testing and data after synthetic events. Drag operations share a browser `DataTransfer`. These checks do not measure artistic quality, real pointer precision, keyboard accessibility or responsive layouts beyond the specified viewport.

## Calibration

Run `uv run --offline --frozen pytest tests/test_app_cases.py tests/test_application.py` in the evaluation guest with the pinned browser installed. Ordinary offline checks parse fixture markup and verify the correspondence between prompts, ordered checks, descriptions and mutations. The optional browser tests render every reference and its one-defect variant through the isolated grader. Each reference must pass all checks, and its variant must fail the named requirement. A skipped browser test leaves calibration unverified.

Keep generated pages, logs and raw captures private. Archive only explicitly reviewed JPEGs matching the attempt hashes. Only run generated pages through the disposable sandbox. Changes to briefs, checks or calibration code alter the application fixture digest. Compare runs using matching fixtures and the same interaction mode.

## Install the optional browser

On the Mac, first complete [guest setup](guest.md). Provision Chromium separately as the unprivileged benchmark login. The installer targets the project's Debian 13 ARM64 guest and checks each downloaded package against `ops/lima/browser.lock` before extraction. It leaves installed system packages unchanged. Keep a private cache of the locked Debian packages to support offline rebuilds. If a pinned version disappears, use a verified cache or review a new lock and recalibrate.

```sh
cfg="$HOME/.lima/maxbrrr/ssh.config"
git archive HEAD -- ops/lima/browser.sh ops/lima/browser.lock |
  ssh -F "$cfg" -o ControlPath=none -o ForwardAgent=no -l benchmark lima-maxbrrr '
    set -e
    cd "$(mktemp -d)"
    tar -xf -
    bash ops/lima/browser.sh
  '
```

For offline provisioning set `BROWSER_CACHE` to a directory of packages inside the guest before invoking the installer. Reinstalling the same lock reuses the bundle. Keep a different existing bundle separate when updating. The grader checks the installed lock stamp and renders a known page before evaluating a suite. Requalify the guest after changes. Other suites do not require a browser.

Chromium runs under the same network-disabled Bubblewrap isolation, cgroup limits and temporary workspace used by other graders. Nested user namespaces are disabled. The driver uses Chromium's `--no-sandbox` only inside that outer boundary and communicates over a private pipe. Never invoke the driver directly. Only the single regular UTF-8 file `index.html` up to 512 KiB enters the fresh renderer. It has no endpoint relay, workspace export or controller mounts. Browser checks run in an isolated JavaScript world. The common checks reject observed external requests, unexpected frames and console errors. Keep the grader isolated even for trusted references.

## Run and inspect

Use the [launch workflow](benchmark-workflow.md) with an already running engine. Replace the profile, target and evidence path below. The single reply must be raw HTML, with no prose, fences or tool calls. The agent writes the file in an empty workspace. The browser runs after submission in both modes.

```sh
uv run brrr run application-single --seed 907 --runner lima --target spark -p PROFILE --evidence .local/spark/evidence.toml
uv run brrr run application --seed 907 --runner lima --target spark -p PROFILE --evidence .local/spark/evidence.toml
uv run brrr gallery SINGLE_RUN PI_RUN
```

Use `run task app-ledger` for one Pi case. For Spark and Strix, use [paired](paired.md) with `--suite application` or `--suite application-single`. Compare identical modes, prompts and budgets across deployments. Pi has a per-response cap and may issue multiple requests. Both modes request the [shared quality allowance](staged-benchmarks.md#shared-quality-allowance) of 32,768 tokens per reply. Neither suite adds a scored warmup example. Budget browser validation separately when reading total cost.

## Offline review of application-v1

Two v1 checks can reject correct pages. A count card can include its own label, and a decorative spoke can intercept the single wheel hit test. Keep the original result, costs, input digest and captures. For a comparison affected by either issue use `application-review-v2` for every run in both modes on every host. Report the two scores separately.

[The reviewer](../ops/regrade_applications.py) checks the source hash and fixture, then uses the original network-disabled grader to render each eligible ledger and illustration twice. It reproduces the original browser checks and runs the revised probes on a fresh page. The same interactions run in order. All unaffected checks must agree. Submission rules, including completion and raw HTML, still apply.

- Count cards may show the exact integer alone or with the matching label immediately before or after it. Multiple numbers, unrelated labels and incorrect values still fail. The three count checks retain all row and bar assertions.
- For each wheel, require a visible hit on **both** sides of its center in the overlap with the train body. Sample at horizontal offsets 5, 9 and 13 on each side and at heights 288, 292 and 296 in the SVG. Keep the contrasting fill requirement. This tests exposure at selected points. It cannot verify every pixel.

Run the additional regression tests in the qualified Linux guest with the original v1 source and the pinned browser. Include both Python files from `ops/` when staging these tests. They are separate from the live runner snapshot.

```sh
uv run --offline --frozen pytest tests/test_app_cases.py tests/test_application.py ops/test_regrade_applications.py
```

Use a completed Lima job and its original virtual environment. From the evaluator checkout on the Mac, set JOB and RUN to the recorded IDs. Confirm the result and job match. The script runs only in the guest and the generated page enters only the existing isolated renderer.

```sh
cfg="$HOME/.lima/maxbrrr/ssh.config"
ssh -F "$cfg" -o ControlPath=none -o ForwardAgent=no -l benchmark lima-maxbrrr \
  "set -eu
   cd ~/jobs/$JOB
   script=\$(mktemp)
   trap 'rm -f -- \"\$script\"' EXIT
   cat > \"\$script\"
   .venv/bin/python -I \"\$script\" $RUN" < ops/regrade_applications.py
```

Review the JSON before saving as `reports/<run-id>.application-review-v2.json` in the archive. Join by run ID, case and trial. Report null verdicts as unresolved. Keep the reviewer SHA-256 consistent across comparisons. Never count the review as a second model attempt. Retain the original cost and exclude offline review duration from model timings.

### Alternative interactions in application-review-v3

Use [application-review-v3](../ops/review_interactions.py) for the Qwen4 campaign. This includes the v2 review above. It separately measures two ambiguities in the original product briefs. Compare it with strict v1 to see how much these interpretations matter.

- The warehouse specifies a dash for empty values. Test a dash or a literal zero only for an empty route. Require every positive remaining distance, legal intermediate step, stock change and move count as before.
- The graph editor requires a pair of clicks and a numeric weight. It does not specify their order. Test the original weight-first sequence and a separate nodes-first sequence. A page must pass a whole sequence on its own, including save, disconnect, restore and invalid edits.

For both tasks reproduce the original evidence from the saved submission first. Require the initial controls and unaffected checks to agree. Retain all submission checks. Only credit an alternate interaction if the entire alternate sequence passes twice in fresh isolated renders. An inconsistent repeat stays unresolved. V3 combines the v2 and v3 script bytes in that order for the reviewer SHA-256. It produces `reports/<run-id>.application-review-v3.json` with the same fields as v2 plus the evidence value `alternative_reproduced` for newly verified successes.

Run both test modules in the guest with `uv run --offline --frozen pytest tests/test_app_cases.py tests/test_application.py ops/test_regrade_applications.py ops/test_review_interactions.py`. Use the following from the Mac for an individual offline review. Substitute the IDs of a completed job and its run. Review the JSON before archiving it.

```sh
cfg="$HOME/.lima/maxbrrr/ssh.config"
COPYFILE_DISABLE=1 tar --no-xattrs -cf - -C ops regrade_applications.py review_interactions.py |
  ssh -F "$cfg" -o ControlPath=none -o ForwardAgent=no -l benchmark lima-maxbrrr "
    set -eu
    cd ~/jobs/$JOB
    stage=\$(mktemp -d)
    trap 'rm -f -- \"\$stage/regrade_applications.py\" \"\$stage/review_interactions.py\" && rmdir \"\$stage\"' EXIT
    tar -xf - -C \"\$stage\"
    .venv/bin/python -B -E -s \"\$stage/review_interactions.py\" $RUN"
```

## Pi application reply allowance

Use `run application --original --pi-app-limit 32768` for a separate larger-output experiment. The legacy default is 16,384 tokens per model reply, capped at a quarter of the context. An explicit limit requires enough context. The 64-request ceiling and the task deadline still apply across turns. Use `--limit` for application-single.

On a local engine that supports it, `--thinking-budget` can hold the reasoning allowance fixed inside either app limit. The Pi bridge sets this value on each request. OpenRouter cannot use this local control. Record requested effort and reported reasoning separately, since a larger completion cap may also change the provider's reasoning allowance. Compare parent and child under a separate change label. A changed cap requires a new input contract, even when the prompts, seeds and fixtures match.
