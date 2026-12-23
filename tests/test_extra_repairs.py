"""Run both sides of each repair against its hidden checks in isolation."""

import pytest

from spark_eval import sandbox
from spark_eval.extra_repairs import EXTRA

REFERENCE = {
    "retry": """
def retry(operation, attempts, delay, cap, sleep):
    if attempts < 1:
        raise ValueError
    for attempt in range(attempts):
        try:
            return operation()
        except TimeoutError:
            if attempt == attempts - 1:
                raise
            sleep(min(cap, delay * 2**attempt))
""",
    "ttl": """
class Cache:
    def __init__(self, clock):
        self.clock = clock
        self.entries = {}

    def put(self, key, value, ttl):
        if ttl <= 0:
            self.entries.pop(key, None)
        else:
            self.entries[key] = (self.clock() + ttl, value)

    def get(self, key, default=None):
        if key in self.entries:
            expires, value = self.entries[key]
            if self.clock() < expires:
                return value
            del self.entries[key]
        return default
""",
    "cancellation": """
async def run_job(job, release):
    try:
        return await job()
    finally:
        await release()
""",
    "parallel": """
import asyncio

async def parallel_map(fn, items, limit):
    if limit < 1:
        raise ValueError
    slots = asyncio.Semaphore(limit)
    async def work(x):
        async with slots:
            return await fn(x)
    return await asyncio.gather(*(work(x) for x in items))
""",
    "jsonl": r"""
import json

def records(chunks):
    parts = []
    number = 1
    for chunk in chunks:
        lines = chunk.split("\n")
        for line in lines[:-1]:
            parts.append(line)
            try:
                yield number, json.loads("".join(parts))
            except json.JSONDecodeError:
                pass
            parts.clear()
            number += 1
        parts.append(lines[-1])
    try:
        yield number, json.loads("".join(parts))
    except json.JSONDecodeError:
        pass
""",
    "csv": """
import csv

def read_table(lines):
    rows = (row for row in csv.reader(lines) if row)
    header = next(rows, [])
    return [dict(zip(header, row, strict=True)) for row in rows]
""",
    "precedence": """
def jobs(argv, env, config):
    value = env.get("JOBS", config.get("jobs", 4))
    for i, arg in enumerate(argv):
        if arg == "--":
            break
        if arg == "--jobs":
            value = argv[i+1] if i+1 < len(argv) else None
        elif arg.startswith("--jobs="):
            value = arg.partition("=")[2]
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value.lstrip("0") or "0")
    if type(value) is not int or not 0 <= value <= 64:
        raise ValueError
    return value
""",
    "traversal": """
from heapq import heapify, heappop, heappush

def build_order(deps):
    remaining = {}
    users = {}
    for task, prerequisites in deps.items():
        remaining[task] = len(set(prerequisites))
        for dependency in set(prerequisites):
            remaining.setdefault(dependency, 0)
            users.setdefault(dependency, []).append(task)
    ready = [task for task in remaining if not remaining[task]]
    heapify(ready)
    order = []
    while ready:
        task = heappop(ready)
        order.append(task)
        for user in users.get(task, []):
            remaining[user] -= 1
            if not remaining[user]:
                heappush(ready, user)
    if len(order) != len(remaining):
        raise ValueError
    return order
""",
    "intervals": """
def free_slots(start, end, busy):
    if start > end:
        raise ValueError
    slots = []
    for left, right in sorted(busy):
        if right < left:
            raise ValueError
        if left == right or right <= start or left >= end:
            continue
        if start < left:
            slots.append((start, left))
        start = max(start, right)
    if start < end:
        slots.append((start, end))
    return slots
""",
    "batches": """
from itertools import batched

def deliver(items, size, send):
    failed = []
    for group in batched(items, size):
        try:
            success = send(list(group))
        except OSError:
            failed.extend(group)
        else:
            failed.extend(x for x, ok in zip(group, success) if not ok)
    return failed
""",
    "aggregation": """
def accumulate(totals, seen, events):
    for event_id, account, delta in events:
        if event_id not in seen:
            totals[account] = totals.get(account, 0) + delta
            seen.add(event_id)
""",
    "resources": """
def with_handles(factories, use):
    handles = []
    error = None
    try:
        for factory in factories:
            handles.append(factory())
        result = use(handles)
    except BaseException as exc:
        error = exc
    for handle in reversed(handles):
        try:
            handle.close()
        except BaseException as exc:
            if error is None:
                error = exc
    if error is not None:
        raise error
    return result
""",
}


@pytest.mark.parametrize("name", REFERENCE)
async def test_extra_repair(tmp_path, name):
    assert list(EXTRA) == list(REFERENCE)
    prompt, checks = EXTRA[name]
    _, broken = prompt.split("\n\n", 1)

    async def grade(code):
        script = code + "\n" + checks
        result = await sandbox.run(
            tmp_path, ["python3", "-I", "-S", "-c", script], timeout=5, discard=True
        )
        assert not result.timed_out and not result.truncated, result
        return result

    original = await grade(broken)
    assert original.returncode == 1 and b"AssertionError" in original.stderr, original
    repaired = await grade(REFERENCE[name])
    assert repaired.returncode == 0, repaired
