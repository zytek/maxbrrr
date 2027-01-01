"""Runs only inside bwrap with generated SQL and inputs, no expected rows."""

import json
import sqlite3
from pathlib import Path


def rows(db):
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
    db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 64)
    db.execute("PRAGMA query_only=ON")
    tables = {"merchants", "rates", "sales", "releases", "packages", "dependencies"}
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE}

    def allow(op, key, func, *_):
        ok = (
            op in allowed
            or (op == sqlite3.SQLITE_READ and key in tables)
            or (
                op == sqlite3.SQLITE_FUNCTION
                and func not in {"load_extension", "readfile", "writefile"}
            )
        )
        return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY

    db.set_authorizer(allow)
    steps = iter(range(1999))
    db.set_progress_handler(lambda: next(steps, None) is None, 1000)
    result = db.execute(Path("answer.sql").read_text())
    if len(result.description or ()) != 4:
        raise ValueError("expected four columns")
    out = result.fetchmany(1025)
    if len(out) > 1024:
        raise ValueError("too many rows")
    return out


for line in Path("inputs").read_text().splitlines():
    with sqlite3.connect(":memory:") as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(json.loads(line))
        try:
            print(json.dumps(rows(db), allow_nan=False))
        except sqlite3.Error as error:
            print(
                json.dumps(
                    {
                        "error": "steps"
                        if getattr(error, "sqlite_errorcode", 0) == sqlite3.SQLITE_INTERRUPT
                        else "query"
                    }
                )
            )
        except (TypeError, ValueError):
            print(json.dumps({"error": "shape"}))
