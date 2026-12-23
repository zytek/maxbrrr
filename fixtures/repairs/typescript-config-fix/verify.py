import json
from pathlib import Path

from grader import report, run

# Node skips type checks. Verify the two exported type names independently
# of runtime behavior. This does not prove structural type compatibility.
TYPE_EXPORTS = r"""
import fs from "node:fs";
import { stripTypeScriptTypes } from "node:module";

const source = fs.readFileSync("config.ts", "utf8");
const js = stripTypeScriptTypes(source);
const names = new Set();
// Strip mode replaces erased tokens with spaces at their original offsets.
// Ignore declaration-like text retained in strings and comments.
for (const match of source.matchAll(/\bexport\s+(?:type|interface)\s+(\w+)/g)) {
  if (js[match.index] === " ") names.add(match[1]);
}
for (const match of source.matchAll(/\bexport\s+(type\s*)?\{([^}]*)\}/g)) {
  for (const specifier of match[2].split(",")) {
    const item = specifier.trim();
    const start = match.index + match[0].indexOf(item, match[0].indexOf("{") + 1);
    if ((match[1] || /^type\s/.test(item)) && js[start] === " ") {
      names.add(item.split(/\s+/).pop());
    }
  }
}
if (names.has("Options") && names.has("Project")) console.log("passed");
"""

DRIVER = """
import { resolveOptions } from "./config.ts";
import fs from "node:fs";

const [project, name, flags] = JSON.parse(fs.readFileSync(0, "utf8"));
// A parsed CLI can leave options present with an undefined value.
if (!("retries" in flags)) flags.retries = undefined;
const first = resolveOptions(project, name, flags);
const second = resolveOptions(project, name, flags);
first.label = "changed";
const third = resolveOptions({}, "missing", {});
console.log(JSON.stringify([second, third, project, flags, first !== second]));
"""

source = {"config.ts": Path("config.ts").read_bytes()}
public = {**source, "test_config.ts": Path("test_config.ts").read_bytes()}
built_in = {"color": True, "retries": 3, "label": "release"}
off = {"color": False, "retries": 0, "label": ""}
project = {"defaults": off, "profiles": {"team": {"retries": 6}}}


def check(config, name, flags, expected):
    status, output = run(
        source,
        "node",
        "--input-type=module",
        "-e",
        DRIVER,
        stdin=json.dumps([config, name, flags]).encode(),
    )
    if status:
        return False
    try:
        # Distinguish false from zero, while allowing different property order.
        actual = json.dumps(json.loads(output), sort_keys=True)
    except (ValueError, RecursionError):
        return False
    return actual == json.dumps([expected, built_in, config, flags, True], sort_keys=True)


report(
    existing_tests=run(public, "node", "test_config.ts") == (0, b"passed\n"),
    exported_types=run(source, "node", "--input-type=module", "-e", TYPE_EXPORTS)
    == (0, b"passed\n"),
    explicit_flags=check({"defaults": built_in}, "prod", off, off),
    explicit_profile=check({"defaults": built_in, "profiles": {"ci": off}}, "ci", {}, off),
    inherited_values=check(project, "team", {"label": "ci"}, {**off, "retries": 6, "label": "ci"}),
    unknown_profile=check(project, "dev", {}, off),
    fresh_defaults=check({}, "dev", {}, built_in),
)
