from pathlib import Path

from grader import report, run

source = {"manifest.sh": Path("manifest.sh").read_bytes()}
public = {**source, "test_manifest.sh": Path("test_manifest.sh").read_bytes()}


def check(*names, terminated=True):
    records = b"\0".join(name.encode() for name in names)
    files = {name: b"" for name in names if name}
    return run(
        {**source, **files}, "bash", "manifest.sh", stdin=records + (b"\0" if terminated else b"")
    ) == (0, b"".join(name.encode() + b"\0" for name in names if name))


# Keep the writer open. A script that buffers until EOF cannot answer this.
STREAM = r"""
coproc FILTER { PATH=/missing /bin/bash manifest.sh; }
printf 'manifest.sh\0' >&"${FILTER[1]}"
IFS= read -r -d '' -t 2 -u "${FILTER[0]}" path || exit 1
printf '%s\0' "$path"
"""

report(
    streaming=run(source, "bash", "-c", STREAM) == (0, b"manifest.sh\0"),
    existing_tests=run(public, "bash", "test_manifest.sh") == (0, b"passed\n"),
    whitespace=check(" leading", "a\tb", "trailing ", "two\nlines"),
    literal_names=check("a*", "abc", "ab?", "-n", r"one\two", "a*"),
    empty_records=check("", "last", "", "last", ""),
    final_record=check("first", "last", terminated=False),
    errors=run(source, "bash", "manifest.sh", stdin=b".\0missing\0manifest.sh\0")
    == (1, b"manifest.sh\0")
    and run(source, "bash", "manifest.sh", stdin=b"missing") == (1, b""),
)
