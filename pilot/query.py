"""Runs only inside bwrap with generated SQL and inputs, no expected rows."""

import json
import sqlite3
from pathlib import Path


def rows(data):
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.executescript(data)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
        db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 64)
        db.execute("PRAGMA query_only=ON")
        allowed = {
            sqlite3.SQLITE_SELECT,
            sqlite3.SQLITE_READ,
            sqlite3.SQLITE_RECURSIVE,
            sqlite3.SQLITE_FUNCTION,
        }
        db.set_authorizer(
            lambda op, *_: sqlite3.SQLITE_OK if op in allowed else sqlite3.SQLITE_DENY
        )
        steps = iter(range(2000))
        db.set_progress_handler(lambda: next(steps, None) is None, 1000)
        result = db.execute(Path("answer.sql").read_text())
        if len(result.description or ()) != 4:
            raise ValueError("expected four columns")
        return result.fetchmany(1024)


for line in Path("inputs").read_text().split("\n")[:-1]:
    try:
        print(json.dumps(rows(json.loads(line)), allow_nan=False))
    except (sqlite3.Error, TypeError, ValueError):
        print('{"query_error":true}')
