import assert from "node:assert/strict";
import { resolveOptions } from "./config.ts";

assert.deepEqual(resolveOptions({}, "prod", {}), {
  color: true, retries: 3, label: "release",
});

const project = {
  defaults: { label: "local" },
  profiles: { prod: { label: "production" } },
};
assert.equal(resolveOptions(project, "dev", {}).label, "local");
assert.equal(resolveOptions(project, "prod", {}).label, "production");
assert.equal(resolveOptions(project, "prod", { label: "dry run" }).label, "dry run");
console.log("passed");
