import assert from "node:assert/strict";
import { formatId } from "./keys.ts";
import { audit, path } from "./routes.ts";

assert.equal(formatId(" A7  "), "a7");
assert.equal(audit(" OX "), "formatId:ox");
assert.equal(path(" XY "), "/v1/items/xy");
console.log("passed");
