# Capture a private Git repair

Use `capture` to turn a small historical fix into a recurring Pi task. The command reads selected Git blobs directly. It needs no checkout, working tree changes, remote access or inference endpoint. It runs the hidden verifier twice in isolation, checks the exact set of failed requirements on the base, then requires all checks to pass on the reference. Only a verified case enters the local task list.

## Worked example

From a full maxbrrr checkout, create `.local/compaction-example/`. This example captures a real change to Pi's compaction event reporting.

The paths in these recipes identify blobs in historical commits. Keep their original spelling when capturing a fix.

Save the following as `.local/compaction-example/recipe.toml`.

```toml
language = "python"
base = "2feedb377f03a8096817c4100d1138d7c7317643"
fix = "9cb0f41779dbb118815cc87c0440c7fb0dfe03d1"
editable = ["src/spark_eval/_pi_child.py"]
visible = []
checks = ["preserve_session", "threshold", "aborted"]
failing = ["threshold", "aborted"]
prompt = """
Edit only _pi_child.py. Preserve existing session events. In _project, add
a boolean threshold to compaction_start indicating whether reason equals
'threshold'. A compaction_end with aborted true must project only the type
and succeeded false. Never copy an aborted summary into the trace.
"""
```

Save the hidden verifier beside the recipe as `verify.py`. The trusted verifier compares the exact output from each isolated job. Keep expected answers outside those jobs. Never import or execute the candidate directly in the verifier.

```python
import json
from pathlib import Path
from grader import report, run

source = {"_pi_child.py": Path("_pi_child.py").read_bytes()}
driver = """
import json, sys
from _pi_child import _project
print(json.dumps(_project(json.load(sys.stdin)), sort_keys=True))
"""


def check(kind, fields, expected):
    event = json.dumps({"type": kind, **fields}).encode()
    output = json.dumps({"type": kind, **expected}, sort_keys=True) + "\n"
    return run(source, "python3", "-c", driver, stdin=event) == (0, output.encode())


report(
    preserve_session=check("session", {}, {}),
    threshold=check("compaction_start", {"reason": "threshold"}, {"threshold": True})
    and check("compaction_start", {"reason": "overflow"}, {"threshold": False}),
    aborted=check(
        "compaction_end", {"aborted": True, "result": {"summary": "omit"}}, {"succeeded": False}
    ),
)
```

Capture once. Save the printed `private-...` ID. Use it with `run task` when a trusted local endpoint is available.

```sh
uv run brrr capture --repo . --recipe .local/compaction-example/recipe.toml
uv run brrr tasks
uv run brrr run task PRIVATE_ID --profile vllm-qwen4
```

## Format and privacy

- Use two full lowercase commit IDs from a trusted local repository. The fix replaces only the editable blobs. Keep visible support files and tests at their base revision. Only selected files and the prompt enter Pi's workspace and request context. Check them for secrets first.
- The v1 format supports Python, Go, TypeScript and Bash. Use `python`, `go`, `typescript` or `bash`. Choose up to 32 regular UTF-8 files of at most 512 KiB each with distinct basenames. Source paths are repository-relative. Each component starts with a letter, digit or underscore and may also contain dots, plus signs and hyphens. The workspace is flat. Use an interpreter explicitly because executable modes are discarded. Keep each isolated job below 4 MiB including base64 and JSON overhead.
- Provide a trusted Python verifier using the [grader helper](../src/maxbrrr/_grader.py). Invoke at most 32 jobs. Choose tools already installed inside the sandbox. Report exactly the listed boolean checks. The `failing` list must name at least one base failure. The harness reserves `edit_scope` and rejects out-of-scope edits.
- The private case lives under `.local/captures/`. It includes the selected base files, commit IDs, prompt and verifier. Retain the source repository and recipe privately to reproduce the extraction. Changing the fixture or grader requires recapture. Captured tasks never enter default suites automatically.
- Shared results contain hashes and numbered checks in recipe order. Case IDs are stable and linkable. Review reports before sharing. Only literal loopback IPs are enabled for private inference by default. Check whether a local endpoint forwards requests elsewhere. For a trusted remote endpoint set `MAXBRRR_PRIVATE_ENDPOINT` on that single command to the exact API base URL without a trailing slash. This authorizes sending task code and tool output to that endpoint. Any external judging needs separate permission.

## Private repair packs

On a Linux evaluator with the sandbox available and the full local Git history, capture six historical repairs from this project in one command.

```bash
pack=$(uv run brrr capture-pack --repo . examples/repairs/*/recipe.toml)
echo "$pack"
```

The examples exercise compaction events, long shell commands, streamed tool identity, context sizing, byte-exact diffs and reasoning-level aliases. They are public recipes for local regression work. Keep genuinely unseen cases and their verifiers under `.local/`. The recipes never include captured workspaces or reference patches. Several verifiers exercise selected Python functions with standard-library stubs in isolated jobs. Those checks cover the specified behavior only.

Pass two to 100 distinct recipe paths from a single trusted repository in the desired order. Every new case must fail the declared checks on the base and pass all checks on the fix. Successful captures survive a later admission failure. Rerunning the pack reuses only matching content-addressed captures. The pack ID binds the ordered list under `.local/packs/`. Keep both this file and the captured directories. Never publish them.

After coordinating access to a trusted endpoint, use `uv run brrr run task "$pack" -p PROFILE` on that Linux client. Each case retains the existing private endpoint restriction, separate workspace and independent grader. Replay reconstructs membership and verifies fingerprints. The standard Lima runner deliberately excludes private files, so it cannot stage these packs. Default suites remain unchanged.
