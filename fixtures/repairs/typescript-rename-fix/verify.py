from pathlib import Path

from grader import report, run

source = {name: Path(name).read_bytes() for name in ("keys.ts", "routes.ts")}
public = {**source, "test_routes.ts": Path("test_routes.ts").read_bytes()}


def check(code, expected, files=source):
    return run(files, "node", "--input-type=module", "-e", code) == (0, (expected + "\n").encode())


consumer = """
import {path, audit} from './routes.ts';
console.log(path(" A/B "), audit(" ΤΑ "));
"""
future = {**source, "keys.ts": b'export function routeKey(s: string) { return "new/" + s; }'}
report(
    existing_tests=run(public, "node", "test_routes.ts") == (0, b"passed\n"),
    new_api=check(
        """
        import {routeKey} from './keys.ts';
        console.log(JSON.stringify(['  A-b ', ' ', ' ÄΩ '].map(s => routeKey(s))));
        """,
        '["a-b","","äω"]',
    ),
    same_alias=check(
        "import {routeKey,formatId} from './keys.ts'; console.log(routeKey === formatId);",
        "true",
    ),
    migrated_consumers=check(consumer, "/v1/items/new%2F%20A%2FB%20 formatId:new/ ΤΑ ", future),
    literal_keys=check(consumer, "/v1/items/a%2Fb formatId:τα"),
)
