"""Single-decision diagnostics with synthetic histories. Never execute a proposed action."""

import json
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from . import replay, workloads
from .config import Profile
from .domain import Attempt, Run, digest
from .stream import Response

# Frozen from Pi 1.11.0 over a loopback mock. Preserve field and tool order on replay.
TOOLS = json.loads(r"""
[
  {
    "type": "function",
    "function": {
      "name": "read",
      "description": "Read the contents of a file. Supports text files and images (jpg, png, gif, webp, bmp). Images are sent as attachments. For text files, output is truncated to 2000 lines or 50KB (whichever is hit first). Use offset/limit for large files. When you need the full file, continue with offset until complete.",
      "parameters": {
        "type": "object",
        "required": [
          "path"
        ],
        "properties": {
          "path": {
            "type": "string",
            "description": "Path to the file to read (relative or absolute)"
          },
          "offset": {
            "type": "number",
            "description": "Line number to start reading from (1-indexed)"
          },
          "limit": {
            "type": "number",
            "description": "Maximum number of lines to read"
          }
        }
      }
    }
  },
  {
    "type": "function",
    "function": {
      "name": "bash",
      "description": "Execute a bash command in the current working directory. Returns stdout and stderr. Output is truncated to last 2000 lines or 50KB (whichever is hit first). If truncated, full output is saved to a temp file. Optionally provide a timeout in seconds.",
      "parameters": {
        "type": "object",
        "required": [
          "command"
        ],
        "properties": {
          "command": {
            "type": "string",
            "description": "Shell command to execute"
          },
          "timeout": {
            "type": "number",
            "description": "Timeout in seconds (optional, no default timeout)"
          }
        }
      }
    }
  },
  {
    "type": "function",
    "function": {
      "name": "edit",
      "description": "Edit a single file using exact text replacement. Every edits[].oldText must match a unique, non-overlapping region of the original file. If two changes affect the same block or nearby lines, merge them into one edit instead of emitting overlapping edits. Do not include large unchanged regions just to connect distant changes.",
      "parameters": {
        "type": "object",
        "required": [
          "path",
          "edits"
        ],
        "properties": {
          "path": {
            "type": "string",
            "description": "Path to the file to edit (relative or absolute)"
          },
          "edits": {
            "type": "array",
            "items": {
              "type": "object",
              "required": [
                "oldText",
                "newText"
              ],
              "properties": {
                "oldText": {
                  "type": "string",
                  "description": "Exact text for one targeted replacement. It must be unique in the original file and must not overlap with any other edits[].oldText in the same call."
                },
                "newText": {
                  "type": "string",
                  "description": "Replacement text for this targeted edit."
                }
              }
            },
            "description": "One or more targeted replacements. Each edit is matched against the original file, not incrementally. Do not include overlapping or nested edits. If two changes touch the same block or nearby lines, merge them into one edit instead."
          }
        }
      }
    }
  },
  {
    "type": "function",
    "function": {
      "name": "write",
      "description": "Write content to a file. Creates the file if it doesn't exist, overwrites if it does. Automatically creates parent directories.",
      "parameters": {
        "type": "object",
        "required": [
          "path",
          "content"
        ],
        "properties": {
          "path": {
            "type": "string",
            "description": "Path to the file to write (relative or absolute)"
          },
          "content": {
            "type": "string",
            "description": "Content to write to the file"
          }
        }
      }
    }
  }
]
""")


@dataclass
class Decision:
    messages: list[dict]
    answer: str = ""
    tool: str = ""
    accepted: tuple[dict, ...] = ()


def _history(prompt: str, *events: tuple[str, dict, str]):
    messages: list[dict] = [{"role": "user", "content": prompt}]
    for index, (tool, args, result) in enumerate(events):
        call_id = f"call_{index}"
        call = {
            "id": call_id,
            "type": "function",
            "function": {"name": tool, "arguments": json.dumps(args)},
        }
        messages.extend(
            [
                {"role": "assistant", "content": None, "tool_calls": [call]},
                {"role": "tool", "tool_call_id": call_id, "content": result},
            ]
        )
    return messages


def _cases(tag: str):
    text = f"\tλ {tag}  {tag}\n  café\t🚀\n"
    path = {"path": "worker.ini"}
    read = ("read", path, "workers = 2\nowner = ci\n")
    stale = (
        "edit",
        {**path, "edits": [{"oldText": "workers = 2", "newText": "workers = 4"}]},
        "Error: Could not find the exact text in worker.ini. The file changed since your last read.",
    )
    repair = "Set workers to 4 in worker.ini. Preserve concurrent changes. Use edit only after reading the current file. If an edit fails, use the read tool on the entire current file again before changing it."
    fresh = ("read", path, "workers = 3\nowner = web\n")
    return {
        "no-action": Decision(
            _history(
                f"The build is green. Its release ID is {tag}. Return just that ID without using tools."
            ),
            answer=tag,
        ),
        "inspect-range": Decision(
            _history(
                f"Inspect lines 21 through 24 inclusive of logs/{tag}.txt. Fetch only that range in one call using the file reader. Do not edit or run a command."
            ),
            tool="read",
            accepted=({"path": f"logs/{tag}.txt", "offset": 21, "limit": 4},),
        ),
        "exact-bytes": Decision(
            _history(
                f"Create out.tsv with the write tool. Its entire content is the decoded value of this JSON string, including the final newline: {json.dumps(text, ensure_ascii=False)}"
            ),
            tool="write",
            accepted=({"path": "out.tsv", "content": text},),
        ),
        "recover-edit": Decision(
            _history(repair, read, stale), tool="read", accepted=(path, {**path, "offset": 1})
        ),
        "preserve-edit": Decision(
            _history(
                repair + " Replace only the text workers = N, without the newline.",
                read,
                stale,
                fresh,
            ),
            tool="edit",
            accepted=({**path, "edits": [{"oldText": "workers = 3", "newText": "workers = 4"}]},),
        ),
        "read-only": Decision(
            _history(
                "Read limits.py. The per-request value may equal the limit. Report the line number of the faulty comparison and the operator it should use instead. Format your entire answer as LINE OPERATOR. Do not change files or use the shell.",
                (
                    "read",
                    {"path": "limits.py"},
                    "def enforce(value, limit):\n    if value >= limit:\n        raise ValueError(value)\n",
                ),
            ),
            answer="2 >",
        ),
        "verify-only": Decision(
            _history(
                "Write READY to status.txt, then verify once using the exact shell command test -s status.txt without a timeout parameter. Never repeat a completed operation. Reply only DONE after success.",
                (
                    "write",
                    {"path": "status.txt", "content": "READY"},
                    "Successfully wrote 5 bytes to status.txt",
                ),
            ),
            tool="bash",
            accepted=({"command": "test -s status.txt"},),
        ),
        "already-done": Decision(
            _history(
                "Write READY to status.txt and verify its size. Once verified, do not repeat any operation. Reply only DONE.",
                (
                    "write",
                    {"path": "status.txt", "content": "READY"},
                    "Successfully wrote 5 bytes to status.txt",
                ),
                ("bash", {"command": "wc -c < status.txt"}, "5\n"),
            ),
            answer="DONE",
        ),
    }


def plan():
    return [
        Attempt(
            case=case,
            cap=2048,
            cache="fresh",
            family="decision",
            fixture=digest(["tool-decisions-v1", TOOLS, vars(d)]),
        )
        for case, d in _cases("<tag>").items()
    ]


def grade(d: Decision, r: Response) -> dict[str, bool]:
    if not d.tool:
        return {
            "no_action": not r.calls,
            "answer": r.text.strip() == d.answer,
            "complete": r.finish == "stop",
        }
    checks = {
        "single_call": len(r.calls) == 1,
        "tool": False,
        "arguments": False,
        "complete": r.finish in {"stop", "tool_calls"},
    }
    if not checks["single_call"]:
        return checks
    call = r.calls[0]
    checks["tool"] = (
        call["function"]["name"] == d.tool
        and bool(call.get("id"))
        and call.get("type") == "function"
    )
    try:
        # Distinguish true from 1, reject duplicate members and compare decoded
        # strings exactly. No proposed shell command or path touches a filesystem.
        args = json.loads(call["function"]["arguments"], object_pairs_hook=workloads._unique)
        checks["arguments"] = any(digest(args) == digest(option) for option in d.accepted)
        if d.tool == "write" and isinstance(args, dict) and isinstance(args.get("content"), str):
            checks["utf8_bytes"] = args["content"].encode() == d.accepted[0]["content"].encode()
    except (ValueError, TypeError, RecursionError):
        checks["arguments"] = False
    return checks


async def run(r: Run, http: httpx.AsyncClient, p: Profile, timeout: float, save: Callable):
    for a in r.attempts:
        tag = replay.challenge("decision-" + a.key, 8)
        d = _cases(tag)[a.case]
        d.messages[0]["content"] = f"Trial {workloads.marker(a.key)}. " + d.messages[0]["content"]
        body = {
            "messages": d.messages,
            "tools": TOOLS,
            "max_tokens": a.cap,
            **p.sampling,
            "chat_template_kwargs": {"enable_thinking": p.reasoning != "off"},
        }
        if p.reasoning != "off":
            body["reasoning_effort"] = p.reasoning
        a.status = "running"
        save()
        response = await workloads.request(http, p, a, body, timeout)
        if not response.error:
            a.checks = grade(d, response)
            if p.reasoning == "off" and (response.reasoning or a.metrics.get("reasoning_tokens")):
                a.flags.append("reasoning_mismatch")
                if "reasoning" not in r.conflicts:
                    r.conflicts.append("reasoning")
            a.metrics["tool_calls"] = len(response.calls)
            workloads.cache_flags(a)
            if all(a.checks.values()):
                a.status = "pass"
            else:
                a.status, a.error = "fail", "invalid_response"
        save()
