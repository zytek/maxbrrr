# Application tasks v1

The six tasks test whether a model can turn a precise product brief into a working offline `index.html`. The same briefs and browser checks apply to single replies and agent workspaces. Each brief specifies the visible controls, DOM identifiers, starting data and synchronous behavior. The page must fit a 1280 × 800 viewport. Only the brief goes to the model.

| Task | Behavior exercised | Defect injected during calibration |
| --- | --- | --- |
| `app-ledger` | Clean edited CSV, account for duplicates, sum signed cents and redraw proportional bars around zero | Bar widths collapse to zero |
| `app-warehouse` | Route around shelves, cancel plans on manual movement and deliver batches in FIFO order | Load the newest batch first |
| `app-scheduler` | Relabel a year boundary in fractional time zones, drag jobs, enforce precedence and undo accepted moves | Allow welding after packing |
| `app-physics` | Advance gravity and damped collisions with adjustable controls and compare against an independent Python calculation | Clamp a wall impact and discard overshoot |
| `app-network` | Edit weighted SVG edges, recompute shortest paths with tie breaking and restore JSON atomically | Keep the first discovered route |
| `app-illustration` | Compose a railway scene with specified SVG geometry, foreground layering and day/night controls | Raise one wheel off the rail |

## Reading failures

Read the ordered checks from the first failure onward. A `control_` check verifies baseline UI or reset behavior. A `challenge_` check exercises a specific requirement. All 42 task checks have short descriptions in `src/maxbrrr/app_cases.py`. Each page keeps state between checks, so a failed move can explain several later failures. Count passing tasks when comparing models. Use individual failures to diagnose them.

The browser also checks for console errors, external requests and unexpected frames. Inspect the private before and after screenshots for context. The last check can return the page to its initial state, so identical screenshots do not prove that interactions failed. A renderer error or missing browser evidence leaves behavior unverified.

The checks sample rendered bounds, computed styles, SVG geometry, hit testing and data after synthetic events. Drag operations share a browser `DataTransfer`. These checks do not measure artistic quality, real pointer precision, keyboard accessibility or responsive layouts beyond the specified viewport.

## Calibration

Run `uv run --offline --frozen pytest tests/test_app_cases.py tests/test_application.py` in the evaluation guest with the pinned browser installed. Ordinary offline checks parse fixture markup and verify the correspondence between prompts, ordered checks, descriptions and mutations. The optional browser tests render every reference and its one-defect variant through the isolated grader. Each reference must pass all checks, and its variant must fail the named requirement. A skipped browser test leaves calibration unverified.

Keep generated pages, logs and screenshots private. Only run generated pages through the disposable sandbox. Changes to briefs, checks or calibration code alter the application fixture digest. Compare runs using matching fixtures and the same interaction mode.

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
