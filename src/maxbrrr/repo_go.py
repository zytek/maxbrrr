"""GoAWK repository exercises. Only the staged source and issue are visible to Pi."""

import hashlib
from pathlib import Path, PurePosixPath

from .domain import digest

# Full sorted path/content manifest, including module, tests, notices and UPSTREAM.md.
TREE_SHA256 = "6e058c2e35c0a34e4065ad3d4e23ffb1f7f47b4bd24be3351828bdaf71d117d6"
MATCH = "repo-go-match"
TRIM = "repo-go-trimheader"
_BUILD = """
Work offline with the bundled module. Build with go build -mod=vendor -o /tmp/goawk .
Keep generated artifacts outside the repository. Only change Go source and optionally
add new Go test files. Leave existing tests, metadata and dependencies unchanged."""

CASES = {
    MATCH: """In character mode (-c), match() reports byte offsets on UTF-8 data.
For example /tmp/goawk -c 'BEGIN { print match("é東京!", /東京/), RSTART, RLENGTH }'
should print 2 2 2. Restore character positions (Unicode code points) for the return
value and RSTART and character counts for RLENGTH. Preserve the default byte behavior,
zero-width matches, and the normal no-match result. The positions must work with substr()."""
    + _BUILD,
    TRIM: """Add the optional trimheader setting to CSV and TSV input modes.
With -i 'csv header trimheader' and the input " City ",Zip followed by a row,
@"City" should select the first column and FIELDS[1] should be City.
Trim leading and trailing Unicode whitespace from parsed header names only.
Keep interior spaces, data values and duplicate-name lookup behavior unchanged.
Support -i, -H and assignment to INPUTMODE. Like header, accept the bare option,
=true and =false, and reject other nonempty values. When enabled include trimheader
after the other settings in the canonical INPUTMODE string. Without header mode it
must never consume or trim data rows. Default behavior must stay unchanged."""
    + _BUILD,
}


def verify(work: Path) -> None:
    if work.is_symlink() or not work.is_dir():
        raise ValueError("Invalid GoAWK root")
    files = {}
    for path in work.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Unexpected GoAWK file type")
        if path.is_file():
            files[path.relative_to(work).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest(files) != TREE_SHA256:
        raise ValueError("GoAWK snapshot changed")


def _replace(work: Path, name: str, old: str, new: str) -> None:
    path = work / name
    data = path.read_text()
    if data.count(old) != 1:
        raise ValueError("Unexpected GoAWK base")
    path.write_text(data.replace(old, new))


# The upstream release is correct. Remove only the match-specific character branch.
_MATCH_BRANCH = """} else if p.chars {
			p.matchStart = num(float64(utf8.RuneCountInString(s[:loc[0]]) + 1))
			p.matchLength = num(float64(utf8.RuneCountInString(s[loc[0]:loc[1]])))
		"""
_BYTE_BRANCH = """} else {
			p.matchStart = num(float64(loc[0] + 1))"""


def prepare(case: str, work: Path) -> None:
    verify(work)
    if case == MATCH:
        _replace(work, "interp/vm.go", _MATCH_BRANCH + _BYTE_BRANCH, _BYTE_BRANCH)
    elif case != TRIM:
        raise ValueError("Unknown GoAWK case")


def solve(case: str, work: Path) -> None:
    """Reference changes for isolated calibration, never applied during candidate grading."""
    if case == MATCH:
        _replace(work, "interp/vm.go", _BYTE_BRANCH, _MATCH_BRANCH + _BYTE_BRANCH)
        return
    if case != TRIM:
        raise ValueError("Unknown GoAWK case")
    config = "interp/interp.go"
    _replace(work, config, "Header bool\n}", "Header bool\n\tTrimHeader bool\n}")
    header = 'if csvConfig.Header {\n\t\ts += " header"\n\t}'
    _replace(
        work, config, header, header + '\n\tif csvConfig.TrimHeader {\n\t\ts += " trimheader"\n\t}'
    )
    _replace(
        work,
        config,
        'case "header":',
        """case "trimheader":
			if val != "" && val != "true" && val != "false" {
				return DefaultMode, CSVInputConfig{}, newError("invalid trimheader value %q", val)
			}
			csvConfig.TrimHeader = val == "" || val == "true"
		case "header":""",
    )
    _replace(
        work,
        "interp/io.go",
        "p.fieldNames = names",
        """if p.csvInputConfig.TrimHeader {
		for i, name := range names {
			names[i] = strings.TrimSpace(name)
		}
	}
	p.fieldNames = names""",
    )


def allowed(case: str, path: str) -> bool:
    """The runner separately rejects edits to any pre-existing test."""
    p = PurePosixPath(path)
    return (
        case in CASES
        and not p.is_absolute()
        and ".." not in p.parts
        and p.as_posix() == path
        and p.suffix == ".go"
        and (len(p.parts) == 1 or p.parts[0] in ("interp", "lexer", "parser", "internal"))
    )


def probes(case: str) -> dict[str, tuple[list[str], bytes, int, bytes]]:
    """CLI checks use exact bytes and exit codes. The expected output stays outside isolation."""
    if case == MATCH:
        dynamic = "{ m=match($0, pattern); print m, RSTART, RLENGTH, substr($0,RSTART,RLENGTH) }"
        program = "{ m=match($0, /猫+/); print m, RSTART, RLENGTH }"
        return {
            "control_bytes": ([program], "té猫猫!\n".encode(), 0, b"4 4 6\n"),
            "control_ascii": (["-c", "-v", "pattern=ab+", dynamic], b"xxabbz\n", 0, b"3 3 3 abb\n"),
            "control_reset": (
                ["-c", '{ match("xyz",/yz/); m=match($0,/notfound/); print m,RSTART,RLENGTH }'],
                b"abc\n",
                0,
                b"0 0 -1\n",
            ),
            "challenge_position": (
                ["-c", "-v", "pattern=ab+", dynamic],
                "🥝ñabbb!\n".encode(),
                0,
                b"3 3 4 abbb\n",
            ),
            "challenge_length": (["-c", program], "a猫猫\n猫\n".encode(), 0, b"2 2 2\n1 1 1\n"),
            "challenge_composed": (
                ["-c", "-v", "pattern=猫+", dynamic],
                "e\u0301😀猫猫!\n".encode(),
                0,
                "4 4 2 猫猫\n".encode(),
            ),
            "challenge_empty": (
                ["-c", "{ m=match($0,/$/); print m,RSTART,RLENGTH }"],
                "Å東\n".encode(),
                0,
                b"3 3 0\n",
            ),
        }
    if case != TRIM:
        raise ValueError("Unknown GoAWK case")
    named = '{print "[" FIELDS[1] "]", "[" @"abc" "]", "[" $2 "]"}'
    data = b'" abc ",x\n" 123 ", 45 \n'
    return {
        "control_default": (["-i", "csv header", named], data, 0, b"[ abc ] [] [ 45 ]\n"),
        "control_invalid": (["-i", "tsv header trimheader=maybe", "{print 1}"], b"a\nb\n", 1, b""),
        "control_legacy": (
            ["-i", "tsv header", '{print FIELDS[2],@"val"}'],
            b"k\tval\nx\ty\n",
            0,
            b"val y\n",
        ),
        "challenge_csv": (
            ["-i", "csv header trimheader", named],
            data,
            0,
            b"[abc] [ 123 ] [ 45 ]\n",
        ),
        "challenge_tsv": (
            ["-i", "tsv trimheader=true", "-H", '{print INPUTMODE; print FIELDS[2],@"a  b"}'],
            "k\t\u00a0a  b\u2003\r\nx\tresult\r\n".encode(),
            0,
            b"tsv header trimheader\na  b result\n",
        ),
        "challenge_assign": (
            [
                'BEGIN { INPUTMODE="csv trimheader header separator=|" } {print INPUTMODE; print @"id", FIELDS[1], FIELDS[2]}'
            ],
            b' id |"id "\nleft|right\n',
            0,
            b"csv separator=| header trimheader\nright id id\n",
        ),
        "challenge_disabled": (
            ["-i", "csv header trimheader=false", named],
            data,
            0,
            b"[ abc ] [] [ 45 ]\n",
        ),
        "challenge_noheader": (
            ["-i", "csv trimheader", '{print "[" $1 "]"}'],
            b"  key  ,b\n  q ,d\n",
            0,
            b"[  key  ]\n[  q ]\n",
        ),
    }
