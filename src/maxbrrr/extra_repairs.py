"""Additional single-turn repairs. Only the first string of each pair is public."""

EXTRA: dict[str, tuple[str, str]] = {
    "retry": (
        """Fix retry(operation, attempts, delay, cap, sleep). Call operation() immediately.
attempts is the total call budget. Raise ValueError before doing anything if it is
less than one. Return any successful result. Retry only TimeoutError (including
subclasses), calling sleep(min(cap, delay * 2**i)) before retry i, starting at i=0.
Propagate the final error unchanged. Never sleep after the last call.

def retry(operation, attempts, delay, cap, sleep):
    for i in range(attempts + 1):
        try:
            return operation()
        except OSError:
            sleep(delay * (i + 1))
            if i == attempts:
                raise""",
        """
from unittest import TestCase

def _check():
    class Slow(TimeoutError):
        pass

    def operation():
        trace.append("call")
        result = next(results)
        if isinstance(result, Exception):
            raise result
        return result

    trace = []
    results = iter([Slow(), TimeoutError(), Slow(), Slow(), False])
    assert retry(operation, 5, 2, 9, trace.append) is False
    assert trace == ["call", 2, "call", 4, "call", 8, "call", 9, "call"]
    trace.clear()
    value = object()
    results = iter([value])
    assert retry(operation, 3, 0, 0, trace.append) is value
    assert trace == ["call"]
    for attempts in (0, -1):
        trace.clear()
        with TestCase().assertRaises(ValueError):
            retry(operation, attempts, 1, 2, trace.append)
        assert not trace

    for error, budget, expected in [
        (Slow(), 1, ["call"]),
        (TimeoutError(), 2, ["call", 3, "call"]),
        (OSError(), 3, ["call"]),
    ]:
        trace.clear()
        results = iter([error] * budget)
        with TestCase().assertRaises(type(error)) as caught:
            retry(operation, budget, 7, 3, trace.append)
        assert caught.exception is error and trace == expected

_check()""",
    ),
    "ttl": (
        """Fix Cache(clock), where clock() returns monotonic time in seconds.
put(key, value, ttl) replaces the old entry for ttl seconds from this write.
A nonpositive ttl deletes the entry. get(key, default=None) returns default on
a miss or at/after expiry. Reads never extend lifetime. Keys are hashable and
any value, including None, can be stored. Keep caches independent.

class Cache:
    def __init__(self, clock):
        self.clock = clock
        self.data = {}

    def put(self, key, value, ttl):
        self.data[key] = (value, ttl)

    def get(self, key, default=None):
        value, expires = self.data.get(key, (None, 0))
        return value or default if self.clock() <= expires else default""",
        """
def _check():
    now = 100
    cache = Cache(lambda: now)
    other = Cache(lambda: now)
    missing = object()
    assert cache.get("x") is None
    cache.put("x", None, 2)
    cache.put(0, False, 4)
    assert other.get("x", missing) is missing
    now = 101.5
    assert cache.get("x", missing) is None
    assert cache.get(0, missing) is False
    cache.put(0, "new", 3)
    now = 102
    assert cache.get("x", missing) is missing
    now = 104
    assert cache.get(0) == "new"
    now = 105
    assert cache.get(0, missing) is missing
    for ttl in (0, -3):
        cache.put("x", "old", 4)
        cache.put("x", "new", ttl)
        assert cache.get("x", missing) is missing

_check()""",
    ),
    "cancellation": (
        """Fix run_job(job, release). Await job() once and return its result.
On success, error or cancellation during job(), always await release() exactly
once to completion before returning or propagating the original exception,
including asyncio.CancelledError. Assume release succeeds and is never cancelled.

async def run_job(job, release):
    try:
        result = await job()
    except BaseException:
        return None
    await release()
    return result""",
        """
import asyncio as _asyncio
from unittest import TestCase

async def _check():
    import asyncio

    async def job():
        log.append("start")
        try:
            if mode == "cancel":
                started.set()
                await asyncio.Event().wait()
            if mode == "error":
                raise error
            return value
        finally:
            log.append("end")

    async def release():
        log.append("release")
        await asyncio.sleep(0)
        log.append("done")

    value = object()
    error = RuntimeError()
    for mode in ("success", "error", "cancel"):
        log = []
        started = asyncio.Event()
        task = asyncio.create_task(run_job(job, release))
        if mode == "success":
            assert await task is value
        elif mode == "error":
            with TestCase().assertRaises(RuntimeError) as caught:
                await task
            assert caught.exception is error
        else:
            await started.wait()
            task.cancel()
            with TestCase().assertRaises(asyncio.CancelledError):
                await task
            assert task.cancelled()
        assert log == ["start", "end", "release", "done"]

_asyncio.run(_check())""",
    ),
    "parallel": (
        """Fix async parallel_map(fn, items, limit). For a finite iterable, await
fn(item) once per item, including duplicates. Start work in input order,
running up to limit calls concurrently (fill available slots even when an
earlier call blocks). Return a list in input order regardless of completion
order. Raise ValueError for limit < 1 even on empty input. Assume fn succeeds.

import asyncio

async def parallel_map(fn, items, limit):
    tasks = [fn(x) for x in items]
    return [await task for task in asyncio.as_completed(tasks)]""",
        """
import asyncio as _asyncio
from unittest import TestCase

async def _check():
    import asyncio

    async def work(x):
        nonlocal active, peak
        started.append(x)
        active += 1
        peak = max(peak, active)
        # The first call can finish only once a slot has been reused.
        if x == limit:
            ready.set()
        if x == 0:
            await asyncio.wait_for(ready.wait(), timeout=1)
        await asyncio.sleep(0)
        active -= 1
        return x * 10

    for limit in (2, 3):
        ready = asyncio.Event()
        active = peak = 0
        started = []
        items = [0, 1, 2, 3, 1, 4]
        assert await parallel_map(work, iter(items), limit) == [0, 10, 20, 30, 10, 40]
        assert started == items and peak == limit and active == 0

    active = peak = 0
    started.clear()
    assert await parallel_map(work, [5, 6], 1) == [50, 60]
    assert peak == 1
    assert await parallel_map(work, [], 2) == []
    for invalid in (0, -1):
        with TestCase().assertRaises(ValueError):
            await parallel_map(work, [], invalid)

_asyncio.run(_check())""",
    ),
    "jsonl": (
        """Fix records(chunks), a lazy generator over arbitrary text chunks.
Split only on LF. Parse each nonblank line with json.loads, including a final
unterminated line. Yield (1-based physical line number, decoded value) for
valid JSON of any type. Skip malformed lines and continue. Yield each complete
record before requesting another chunk.

import json

def records(chunks):
    for i, chunk in enumerate(chunks, 1):
        for line in chunk.splitlines():
            if line.strip():
                yield i, json.loads(line)""",
        r"""
assert list(records(["1\n2\n"])) == [(1, 1), (2, 2)]
data = ' \n{"a":1}\r\nbad\nnull\n[2,3]\n\t\nfalse\n"a\u2028b"\n0'
expected = [(2, {"a": 1}), (4, None), (5, [2, 3]), (7, False), (8, "a\u2028b"), (9, 0)]
assert list(records(iter(data))) == expected
assert list(records(["", data, ""])) == expected
assert list(records([])) == []
assert list(records(["{", "oops"])) == []

def _source():
    yield '1\n2\n{"x"'
    raise AssertionError("read ahead")

stream = iter(records(_source()))
assert next(stream) == (1, 1)
assert next(stream) == (2, 2)""",
    ),
    "csv": (
        """Fix read_table(lines). Input is a one-pass iterable of physical text
lines with original line endings, in Python's csv.excel dialect. Return a list
of dictionaries keyed by the first nonempty row (unique column names).
Ignore empty rows, preserve whitespace, quoted line endings and empty fields.
Return [] for missing or header-only data. Raise ValueError on a nonempty
row with too few or too many fields. Assume valid CSV quoting.

def read_table(lines):
    rows = [line.strip().split(",") for line in lines if line.strip()]
    return [dict(zip(rows[0], row)) for row in rows[1:]]""",
        r"""
from unittest import TestCase

lines = ['\r\n', '"a,b",note,last\r\n', '1,"he said ""hi""\r\n', '\r\n',
         'there",\r\n', '\n', ' 2 ,," end "']
assert read_table(iter(lines)) == [
    {"a,b": "1", "note": 'he said "hi"\r\n\r\nthere', "last": ""},
    {"a,b": " 2 ", "note": "", "last": " end "},
]
assert read_table(["name\n", '""\n', "\n", " \n"]) == [{"name": ""}, {"name": " "}]
for lines in ([], ["\n"], ["a,b\n"]):
    assert read_table(iter(lines)) == []
for row in ("1\n", "1,2,\n"):
    with TestCase().assertRaises(ValueError):
        read_table(iter(["a,b\n", row]))""",
    ),
    "precedence": (
        """Fix jobs(argv, env, config). Resolve the worker count from the last
--jobs N or --jobs=N before a standalone --, then env["JOBS"], then
config["jobs"], then default 4. Ignore unrelated arguments. A separate N is
missing if absent or if the token after --jobs starts with --.
Validate only the winning value. Accept integers (excluding bool) or strings
of ASCII decimal digits, in range 0..64 inclusive. Raise ValueError for a
missing or invalid winning value. Do not modify the inputs.

def jobs(argv, env, config):
    value = config.get("jobs") or env.get("JOBS") or 4
    if "--jobs" in argv:
        value = argv[argv.index("--jobs") + 1]
    return int(value)""",
        """
from unittest import TestCase

assert jobs([], {}, {}) == 4
assert jobs(["--jobs-extra=8", "--", "--jobs=2"], {}, {"jobs": 0}) == 0
assert jobs([], {"JOBS": "00"}, {"jobs": 5}) == 0
args = ["--jobs=bad", "--jobs", "08", "--jobs=64", "--", "--jobs", "2"]
env, config = {"JOBS": "bad"}, {"jobs": 9}
assert jobs(args, env, config) == 64
assert args == ["--jobs=bad", "--jobs", "08", "--jobs=64", "--", "--jobs", "2"]
assert env == {"JOBS": "bad"} and config == {"jobs": 9}
assert jobs(["--jobs", "--jobs", "7"], {}, {}) == 7
assert jobs(["--jobs=6", "--jobs", "0"], {"JOBS": "5"}, {}) == 0
for argv in (["--jobs"], ["--jobs=1", "--jobs", "--"], ["--jobs="], ["--jobs=65"]):
    with TestCase().assertRaises(ValueError):
        jobs(argv, {"JOBS": "2"}, {})
for bad in (None, -1, 65, False, 2.5, "", " 2", "+2", "٣"):
    with TestCase().assertRaises(ValueError):
        jobs([], {}, {"jobs": bad})
with TestCase().assertRaises(ValueError):
    jobs([], {"JOBS": ""}, {"jobs": 1})""",
    ),
    "traversal": (
        """Fix build_order(deps). deps maps string task names to lists of
prerequisite names. Include names appearing only as prerequisites (they have
no dependencies). Return a list containing each name once, always picking the
lexicographically smallest currently ready name. Ignore duplicate edges.
Raise ValueError for any cycle, including self-dependencies. Preserve input.

def build_order(deps):
    result = []
    for name in sorted(deps):
        if all(d in result for d in deps[name]):
            result.append(name)
    return result""",
        """
from copy import deepcopy
from unittest import TestCase

assert build_order({}) == []
deps = {"z": [], "c": ["a", "b", "b"], "b": ["a"], "d": ["a", "c"], "f": ["e"]}
before = deepcopy(deps)
assert build_order(deps) == ["a", "b", "c", "d", "e", "f", "z"]
assert deps == before
assert build_order({"a": ["z"], "b": [], "c": ["b"]}) == ["b", "c", "z", "a"]
for graph in ({"x": ["x"]}, {"ok": [], "a": ["b"], "b": ["c"], "c": ["a", "ok"]}):
    with TestCase().assertRaises(ValueError):
        build_order(graph)""",
    ),
    "intervals": (
        """Fix free_slots(start, end, busy). Find the maximal positive-length
free intervals inside [start, end), as a sorted list of (left, right) tuples.
busy is an unsorted iterable of half-open integer intervals, possibly touching,
nested, duplicated or outside the window. Ignore empty intervals. Raise
ValueError for any reversed interval or window. Do not mutate input or
enumerate individual time units.

def free_slots(start, end, busy):
    slots = []
    for left, right in sorted(busy):
        if start < left:
            slots.append((start, left - 1))
        start = right + 1
    if start < end:
        slots.append((start, end))
    return slots""",
        """
from unittest import TestCase

busy = [(8, 11), (4, 6), (-3, 1), (2, 5), (3, 4), (6, 7), (2, 5), (1, 1)]
before = busy.copy()
assert free_slots(0, 10, busy) == [(1, 2), (7, 8)]
assert busy == before
assert free_slots(-5, 5, iter([(-9, -5), (5, 8), (0, 0)])) == [(-5, 5)]
assert free_slots(1, 5, [(0, 6)]) == []
assert free_slots(0, 0, []) == []
assert free_slots(0, 10**12, [(1, 2)]) == [(0, 1), (2, 10**12)]
for args in ((1, 0, []), (1, 4, [(1, 4), (9, 8)]), (0, 0, [(2, 1)])):
    with TestCase().assertRaises(ValueError):
        free_slots(*args)""",
    ),
    "batches": (
        """Fix deliver(items, size, send). Consume a one-pass iterable in
consecutive lists of length size (last may be shorter). Send each nonempty list
once, before reading the next batch. send(batch) returns one bool per item
(True means success). If it raises OSError, count the whole batch as failed
and continue. Propagate other exceptions. Return a list of failed items in
input order with duplicates. Raise ValueError before reading if size <= 0.

def deliver(items, size, send):
    failed = []
    items = list(items)
    for i in range(0, len(items), size):
        batch = items[i:i+size]
        if not all(send(batch)):
            failed.extend(batch)
    return failed""",
        """
from unittest import TestCase

def _check():
    calls = []

    def source():
        yield from [1, 2, 1]
        assert calls == [[1, 2, 1]]
        yield from [3, 4, 5, 6, 7]

    def send(batch):
        assert isinstance(batch, list) and batch
        calls.append(batch.copy())
        if len(calls) == 2:
            raise OSError()
        return [x % 2 == 0 for x in batch]

    assert deliver(source(), 3, send) == [1, 1, 3, 4, 5, 7]
    assert calls == [[1, 2, 1], [3, 4, 5], [6, 7]]
    calls.clear()
    assert deliver(iter([2, 4]), 2, send) == []
    assert deliver([], 3, send) == []
    assert calls == [[2, 4]]

    def fail(*args):
        raise RuntimeError()

    with TestCase().assertRaises(RuntimeError):
        deliver([1], 1, fail)
    for size in (0, -1):
        with TestCase().assertRaises(ValueError):
            deliver(iter(fail, None), size, send)

_check()""",
    ),
    "aggregation": (
        """Fix accumulate(totals, seen, events). Update the given account-to-int
dict and set of processed IDs in place. Return None. events is a one-pass
iterable of (event_id, account, signed_integer_delta). Apply only the first
occurrence of each ID globally across accounts and calls. Ignore repeats even
when payloads differ. Keep zero balances and record zero deltas. Account and
ID are strings, possibly empty.

def accumulate(totals, seen, events):
    for event_id, account, delta in events:
        if event_id not in seen and delta:
            totals[account] = delta
            seen.add((account, event_id))""",
        """
def _check():
    totals, seen = {"x": 4, "keep": 3}, {"old"}
    part = [("old", "x", 5), ("", "x", -4), ("a", "y", 0), ("", "y", 9)]
    assert accumulate(totals, seen, iter(part)) is None
    assert totals == {"x": 0, "keep": 3, "y": 0}
    assert seen == {"old", "", "a"}

    more = [("a", "x", 3), ("b", "y", -2), ("c", "y", -2), ("d", "", 0)]
    for chunk in (more, part + more, []):
        assert accumulate(totals, seen, iter(chunk)) is None
        assert totals == {"x": 0, "keep": 3, "y": -4, "": 0}
        assert seen == {"old", "", "a", "b", "c", "d"}
    fresh, ids = {}, set()
    accumulate(fresh, ids, iter(part))
    assert fresh == {"x": 1, "y": 0} and ids == {"old", "", "a"}

_check()""",
    ),
    "resources": (
        """Fix with_handles(factories, use). Call each zero-argument factory in
order and pass a list of acquired handles to use once. Return its result.
On every exit, including partial acquisition failure, call close() exactly
once per acquired handle in reverse order, even if a close fails. Propagate
the original factory or use exception if present, otherwise the first close
exception. Assume factories is a finite iterable and handles have close().

def with_handles(factories, use):
    handles = [factory() for factory in factories]
    try:
        return use(handles)
    finally:
        for handle in handles:
            handle.close()""",
        """
from unittest import TestCase

def _check():
    class Handle:
        def __init__(self, i):
            self.i = i
            record("open", i)

        def close(self):
            record("close", self.i)

    def use(handles):
        assert isinstance(handles, list)
        record("use", tuple(h.i for h in handles))
        return value

    def record(action, arg):
        event = action, arg
        log.append(event)
        if event in failures:
            raise failures[event]

    value = object()
    log, failures = [], {}
    assert with_handles(iter([]), use) is value
    assert log == [("use", ())]
    opened = [("open", i) for i in range(3)]
    used = ("use", (0, 1, 2))
    closed = [("close", i) for i in (2, 1, 0)]
    for faults in ([], [opened[1]], [opened[2], closed[1]], [used, *closed], closed[1:]):
        log = []
        failures = {event: RuntimeError(event) for event in faults}
        factories = (lambda i=i: Handle(i) for i in range(3))
        if faults:
            with TestCase().assertRaises(RuntimeError) as caught:
                with_handles(factories, use)
            assert caught.exception is failures[faults[0]]
        else:
            assert with_handles(factories, use) is value
        if opened[1] in faults:
            assert log == opened[:2] + closed[2:]
        elif opened[2] in faults:
            assert log == opened + closed[1:]
        else:
            assert log == opened + [used] + closed

_check()""",
    ),
}
