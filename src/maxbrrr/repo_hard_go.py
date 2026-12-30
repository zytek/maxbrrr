"""GoAWK integration issues. Never put reference changes or check drivers in the task tree."""

import json
from pathlib import Path

from . import repo_go

CAPTURES = "repo-go-captures"
FPAT = "repo-go-fpat"
QUOTE = "repo-go-quoteall"
FIELDS = "repo-go-fields"
SUB = "repo-go-substitute"
ARRAYS = "repo-go-arrays"

CASES = {
    CAPTURES: """Extend AWK match(text, regex) with an optional third argument naming an array.
Support regex literals, runtime patterns and array parameters in user functions.
Clear the array on every call, including misses. Store full match at index 0,
participating subgroups at their original 1-based indices and omit nonparticipating
groups. Keep participating empty strings. For each stored i set a[i,"start"] and
a[i,"length"] with the same units as RSTART and RLENGTH (1-based position in the
original text and count in bytes, or Unicode code points with -c). Honor SUBSEP.
Preserve existing return values, RSTART, RLENGTH and two-argument match. Reject
scalar destinations and expressions. Keep disassembly and opcode names working.""",
    FPAT: """Add FPAT as an AWK special variable for field extraction in plain input mode.
Assigning a nonempty pattern enables it. Reject invalid regexes at assignment.
Fields are successive nonempty leftmost-longest matches, with AWK numeric-string
semantics. No matches gives NF=0. Snapshot the active pattern when a record is
read or $0 assigned, even when fields are accessed lazily. Include plain getline.
Setting FS deactivates FPAT but preserves its readable text. Setting FPAT="" uses
the latest FS. Honor -v, keep split() using FS, let CSV/TSV input take precedence,
and preserve field writes, $0 reconstruction and ResetVars behavior.""",
    QUOTE: """Implement quoteall for CSV and TSV output via -o and OUTPUTMODE.
Accept bare quoteall, quoteall=true, quoteall=false. Reject other values including
quoteall=. Canonical OUTPUTMODE must put enabled quoteall after any non-default
separator and omit disabled quoteall. Quote every output field, even empty,
numeric or Unicode values, double embedded double quotes and preserve embedded
line breaks on Linux. Support custom separators. Apply the same encoding when
rebuilding $0 after assigning fields or NF. Keep printf and bare print unchanged,
including after switching back to normal output. Do not change input parsing,
ordinary minimal quoting or field conversion rules.""",
    FIELDS: """Fix related field-splitting regressions. Changing FS during an action
must not reinterpret an already-read record whose fields have not yet been accessed.
Preserve the separator and compiled regex from record acquisition (also plain
getline) or assignment to $0. Subsequent records and split(s,a) use the latest FS.
Regex separators must retain leading and trailing empty fields, ignore zero-width
matches, and work in split as well as record parsing. In paragraph mode (RS="")
also split on embedded newlines for a single-character FS, including Unicode,
without applying that rule to multicharacter regexes. Keep empty records and
ordinary whitespace behavior intact. Preserve GoAWK's special case for empty
separators, including split(s,a,//), which splits into individual characters.""",
    SUB: r"""Repair sub and gsub replacement and writeback behavior. With no matches
preserve the target's original value and type, including field references that
must not rebuild $0, change NF or normalize spacing. This includes NF itself
as the target. A successful substitution on NF must update the field count
and rebuild the record normally. For replacement strings
AFTER AWK literal parsing, & expands the match, \& means literal &, \\ means
one backslash and a backslash before anything else stays literal. Handle mixed
escapes, trailing backslashes and replacements without ampersands. Keep first
vs global counts, array lvalue side effects, matched field rebuilding and
Unicode zero-width substitutions working.""",
    ARRAYS: """Fix destructive array operations in the interpreter. split must replace
all destination entries, including stale nonnumeric keys on empty input.
delete a must clear every key, not just integer positions, and delete a[k] must
respect the exact string key (including leading zeros and composite SUBSEP keys).
These operations must affect the caller through nested array parameters and
aliases, without touching unrelated arrays. Preserve numeric-string values,
literal vs regex separators and evaluation of the split source before clearing
the destination. Keep the public API.""",
}
for _case in CASES:
    CASES[_case] += """
Use the offline Go module. Build with go build -mod=vendor -o /tmp/goawk .
Keep artifacts outside the source tree. Only edit Go source and add new Go tests.
Leave existing tests, metadata and dependencies unchanged."""

_VM = "interp/vm.go"
_IO = "interp/io.go"
_INTERP = "interp/interp.go"
_FUNC = "interp/functions.go"
_AST = "internal/ast/specialvars.go"
_OPSTR = "internal/compiler/opcode_string.go"

# Each regression is introduced into an otherwise untouched, verified snapshot.
# Keep the old and new sides unique so reference restoration is deterministic.
_BUGS = {
    FIELDS: [
        (
            _INTERP,
            "p.fieldSepRegex = re\n\t\t}",
            (
                "p.fieldSepRegex = re\n\t\t}\n\t\tp.savedFieldSep = p.fieldSep"
                "\n\t\tp.savedFieldSepRegex = p.fieldSepRegex"
            ),
        ),
        (
            _IO,
            "fields = append(fields, line[prevIndex:])",
            "if prevIndex < len(line) {\n\t\tfields = append(fields, line[prevIndex:])\n\t}",
        ),
        (
            _IO,
            'p.recordSep == "" && utf8.RuneCountInString(p.savedFieldSep) == 1',
            'p.recordSep == "" && p.savedFieldSep == " "',
        ),
    ],
    SUB: [
        (_VM, "if n.num() > 0 {", "if n.num() >= 0 {"),
        (_VM, "if n > 0 {\n\t\t\tin = str(out)\n\t\t}", "in = str(out)"),
        (
            _FUNC,
            r'literal := !strings.ContainsAny(repl, "&\\")',
            r'literal := !strings.Contains(repl, "&")',
        ),
        (_FUNC, r"r = append(r, '\\', repl[i])", "r = append(r, repl[i]) // unescape"),
    ],
    ARRAYS: [
        (_FUNC, "array := make(map[string]value, len(parts))", "array := p.array(scope, index)"),
        (
            _VM,
            "index := p.toString(p.pop())\n\t\t\tdelete(array, index)",
            "index := p.toString(num(p.pop().num()))\n\t\t\tdelete(array, index)",
        ),
        (
            _VM,
            "for k := range array {\n\t\t\t\tdelete(array, k)\n\t\t\t}",
            "for i, n := 1, len(array); i <= n; i++ {\n\t\t\t\tdelete(array, p.toString(num(float64(i))))\n\t\t\t}",
        ),
    ],
}


def prepare(case: str, work: Path) -> None:
    if case not in CASES:
        raise ValueError("Unknown Go task")
    repo_go.verify(work)
    for path, old, bad in _BUGS.get(case, []):
        repo_go._replace(work, path, old, bad)


def allowed(case: str, name: str) -> bool:
    return case in CASES and repo_go.allowed(repo_go.MATCH, name)


def _captures(work: Path):
    edit = repo_go._replace
    edit(
        work,
        "parser/parser.go",
        """p.expect(lexer.RPAREN)
		return &ast.CallExpr{Func: lexer.F_MATCH, Args: []ast.Expr{str, regex}}""",
        """args := []ast.Expr{str, regex}
        if p.tok == lexer.COMMA {
            p.commaNewlines()
            name, pos := p.expectName()
            args = append(args, &ast.VarExpr{Name: name, Pos: pos})
        }
        p.expect(lexer.RPAREN)
        return &ast.CallExpr{Func: lexer.F_MATCH, Args: args}""",
    )
    edit(
        work,
        "internal/resolver/resolve.go",
        "case lexer.F_SPLIT:",
        """case lexer.F_MATCH:
            ast.WalkExprList(v, n.Args[:2])
            if len(n.Args) == 3 {
                a := n.Args[2].(*ast.VarExpr)
                v.r.recordVar(v.curFunc, a.Name, Array, a.Pos)
            }
        case lexer.F_SPLIT:""",
    )
    edit(
        work,
        "internal/compiler/compiler.go",
        "case lexer.F_SPLIT:",
        """case lexer.F_MATCH:
            if len(e.Args) == 3 {
                c.expr(e.Args[0])
                c.expr(e.Args[1])
                scope, index := c.arrayInfo(e.Args[2].(*ast.VarExpr).Name)
                c.add(CallCaptures, Opcode(scope), opcodeInt(index))
                return
            }
        case lexer.F_SPLIT:""",
    )
    edit(work, "internal/compiler/opcodes.go", "\n\tEndOpcode", "\n\tCallCaptures\n\tEndOpcode")
    edit(work, _OPSTR, "_ = x[EndOpcode-94]", "_ = x[CallCaptures-94]\n\t_ = x[EndOpcode-95]")
    edit(work, _OPSTR, "GetlineArrayEndOpcode", "GetlineArrayCallCapturesEndOpcode")
    edit(work, _OPSTR, "868, 877}", "868, 880, 889}")
    edit(
        work,
        "internal/compiler/disassembler.go",
        "case CallSplit:",
        """case CallCaptures:
            scope := resolver.Scope(d.fetch())
            index := int(d.fetch())
            d.writeOpf("CallCaptures %s", d.arrayName(scope, index))
        case CallSplit:""",
    )
    edit(work, _VM, '"math"', '"math"\n    "strconv"')
    edit(
        work,
        _VM,
        "case compiler.CallSplit:",
        """case compiler.CallCaptures:
            array := p.array(resolver.Scope(code[ip]), int(code[ip+1]))
            ip += 2
            text, pattern := p.peekPop()
            s := p.toString(text)
            re, err := p.compileRegex(p.toString(pattern))
            if err != nil { return err }
            for k := range array { delete(array, k) }
            p.matchStart, p.matchLength = num(0), num(-1)
            loc := re.FindStringSubmatchIndex(s)
            for i := 0; i < len(loc); i += 2 {
                lo, hi := loc[i], loc[i+1]
                if lo < 0 { continue }
                k := strconv.Itoa(i/2)
                start, size := lo+1, hi-lo
                if p.chars {
                    start = 1 + utf8.RuneCountInString(s[:lo])
                    size = utf8.RuneCountInString(s[lo:hi])
                }
                array[k] = str(s[lo:hi])
                array[k+p.subscriptSep+"start"] = num(float64(start))
                array[k+p.subscriptSep+"length"] = num(float64(size))
                if i == 0 { p.matchStart, p.matchLength = num(float64(start)), num(float64(size)) }
            }
            p.replaceTop(p.matchStart)
        case compiler.CallSplit:""",
    )


def _fpat(work: Path):
    edit = repo_go._replace
    edit(work, _AST, "V_LAST = V_SUBSEP", "V_FPAT\n    V_LAST = V_FPAT")
    edit(work, _AST, '"FS":', '"FPAT": V_FPAT,\n    "FS":')
    edit(work, _AST, "case V_FS:", 'case V_FPAT: return "FPAT"\n    case V_FS:')
    edit(
        work,
        _INTERP,
        "savedFieldSepRegex *regexp.Regexp",
        """savedFieldSepRegex *regexp.Regexp
    fieldPattern string
    activePattern, savedPattern *regexp.Regexp""",
    )
    edit(
        work,
        _INTERP,
        "return str(p.fieldSep)",
        "return str(p.fieldSep)\n    case ast.V_FPAT: return str(p.fieldPattern)",
    )
    edit(
        work,
        _INTERP,
        "case ast.V_FS:\n\t\tp.fieldSep =",
        """case ast.V_FPAT:
        pattern := p.toString(v)
        var compiled *regexp.Regexp
        if pattern != "" {
            var err error
            compiled, err = p.compileRegex(pattern)
            if err != nil { return err }
        }
        p.fieldPattern, p.activePattern = pattern, compiled
    case ast.V_FS:
        p.activePattern = nil
        p.fieldSep =""",
    )
    edit(
        work,
        _IO,
        "p.savedFieldSep = p.fieldSep",
        "p.savedPattern = p.activePattern\n    p.savedFieldSep = p.fieldSep",
    )
    edit(
        work,
        _IO,
        'case p.savedFieldSep == " ":',
        """case p.savedPattern != nil:
        p.fields = p.fields[:0]
        for _, field := range p.savedPattern.FindAllString(p.line, -1) {
            if field != "" { p.fields = append(p.fields, field) }
        }
    case p.savedFieldSep == " ":""",
    )
    edit(
        work,
        _IO,
        'p.inputMode == DefaultMode && p.recordSep == ""',
        'p.inputMode == DefaultMode && p.savedPattern == nil && p.recordSep == ""',
    )
    edit(
        work,
        "interp/newexecute.go",
        "p.fieldSepRegex = nil",
        'p.fieldPattern, p.activePattern, p.savedPattern = "", nil, nil\n    p.fieldSepRegex = nil',
    )


def _quote(work: Path):
    edit = repo_go._replace
    edit(work, _INTERP, "Separator rune\n}", "Separator rune\n    QuoteAll bool\n}")
    edit(
        work,
        _INTERP,
        "return s\n}\n\nfunc parseOutputMode",
        'if csvConfig.QuoteAll { s += " quoteall" }\n    return s\n}\n\nfunc parseOutputMode',
    )
    edit(
        work,
        _INTERP,
        'default:\n\t\t\treturn DefaultMode, CSVOutputConfig{}, newError("invalid output mode key %q", key)',
        """case "quoteall":
            if field != key && val != "true" && val != "false" {
                return DefaultMode, CSVOutputConfig{}, newError("invalid quoteall value")
            }
            csvConfig.QuoteAll = val != "false"
        default:
            return DefaultMode, CSVOutputConfig{}, newError("invalid output mode key %q", key)""",
    )
    edit(
        work,
        _IO,
        "var flush func() error",
        r"""if p.csvOutputConfig.QuoteAll {
        var row strings.Builder
        for i, field := range fields {
            if i > 0 { row.WriteRune(p.csvOutputConfig.Separator) }
            row.WriteByte('"')
            row.WriteString(strings.ReplaceAll(field, "\"", "\"\""))
            row.WriteByte('"')
        }
        row.WriteByte('\n')
        return writeOutput(output, row.String(), p.newlineOutputCRLF)
    }
    var flush func() error""",
    )


def _fix_nf(tree: Path) -> None:
    # The built-in leaves [count, value]. Storing even an unchanged NF
    # rebuilds $0. Pop the unused value on a miss, keeping the count.
    old = "\t\t\t\tc.add(CallBuiltin, Opcode(op))\n\t\t\t\tc.assign(target)"
    new = """\t\t\t\tc.add(CallBuiltin, Opcode(op))
                name := target.(*ast.VarExpr).Name
                if scope, _ := c.scalarInfo(name); scope == resolver.Special && name == "NF" {
                    c.add(Swap)
                    c.add(Dupe)
                    missing := c.jumpForward(JumpFalse)
                    c.add(Swap)
                    c.assign(target)
                    done := c.jumpForward(Jump)
                    c.patchForward(missing)
                    c.add(Swap)
                    c.add(Drop)
                    c.patchForward(done)
                } else {
                    c.assign(target)
                }"""
    repo_go._replace(tree, "internal/compiler/compiler.go", old, new.replace("    ", "\t"))


def solve(case: str, work: Path):
    if case in _BUGS:
        for path, old, bad in reversed(_BUGS[case]):
            repo_go._replace(work, path, bad, old)
        if case == SUB:
            _fix_nf(work)
    else:
        {CAPTURES: _captures, FPAT: _fpat, QUOTE: _quote}[case](work)


def _check(program: str, expected: str, stdin: str = "", *flags: str, code: int = 0):
    return [*flags, program], stdin.encode(), code, expected.encode()


def _captures_checks():
    return {
        "control_two": _check('BEGIN{print match("abcd",/bc/),RSTART,RLENGTH}', "2 2 2\n"),
        "control_scalar": _check('BEGIN{x=3; print match("ab",/a/,x)}', "", code=1),
        "control_expression": _check('BEGIN{print match("a",/a/,a[1])}', "", code=1),
        "challenge_groups": _check(
            'BEGIN{n=match("!baaa",/(b)(a+)/,a); print n,RSTART,RLENGTH,a[0],a[1],a[2],length(a)}',
            "2 2 4 baaa b aaa 9\n",
        ),
        "challenge_metadata": _check(
            'BEGIN{SUBSEP=":"; re="(x)([0-9]+)"; match("__x123",re,a); print a["2:start"],a[2,"length"],a[0,"start"]}',
            "4 3 3\n",
        ),
        "challenge_utf8": _check(
            '{n=match($0,/(猫)(界+)/,a); print n,RSTART,RLENGTH,a[2,"start"],a[2,"length"],a[2]}',
            "2 2 3 3 2 界界\n",
            "😀猫界界!\n",
            "-c",
        ),
        "challenge_bytes": _check(
            '{match($0,/(猫)/,a); print RSTART,RLENGTH,a[1,"start"],a[1,"length"]}',
            "3 3 3 3\n",
            "é猫\n",
        ),
        "challenge_optional": _check(
            'BEGIN{match("b",/(a)?(b)()/,a); print (1 in a),(3 in a),a[2],a[3,"start"],a[3,"length"],length(a)}',
            "0 1 b 2 0 9\n",
        ),
        "challenge_clear": _check(
            'BEGIN{a["old"]=2; match("x",/x/,a); print length(a); n=match("x",/y/,a); print n,RSTART,RLENGTH,length(a)}',
            "3\n0 0 -1 0\n",
        ),
        "challenge_parameter": _check(
            'function scan(s,a){return match(s,/(ab|a)/,a)} BEGIN{n=scan("zab",x); print n,x[1],x[1,"length"]}',
            "2 ab 2\n",
        ),
    }


def _fpat_checks():
    return {
        "control_default": _check("{print NF,$1,$2}", "2 x y\n", "  x   y\n"),
        "control_csv": _check(
            'BEGIN{FPAT="[0-9]+"}{print NF,$1,$2}', "2 a,b 7\n", '"a,b",7\n', "-i", "csv"
        ),
        "control_split": _check(
            'BEGIN{FS=":"; FPAT="[0-9]+"; n=split("x:21",a); print n,a[1],a[2]}', "2 x 21\n"
        ),
        "challenge_longest": _check(
            'BEGIN{FPAT="a|ab|[0-9]+"}{print NF,$1,$2,($2<10)}', "2 ab 02 1\n", "#ab-02\n"
        ),
        "challenge_empty": _check(
            'BEGIN{FPAT="x*"}{print NF,"[" $1 "]"}', "0 []\n2 [xx]\n", "abc\nxx--x\n"
        ),
        "challenge_snapshot": _check(
            'BEGIN{FPAT="[a-z]+"} NR==1{FPAT="[0-9]+"} {print NF,$1,$2}',
            "2 ab cd\n2 23 45\n",
            "ab23cd45\nab23cd45\n",
        ),
        "challenge_fs": _check(
            'BEGIN{FPAT="[0-9]+"; $0="x1 y2"; FS=":"; print $1,$2,FPAT; $0="k:w"; print NF,$2}',
            "1 2 [0-9]+\n2 w\n",
        ),
        "challenge_getline": _check(
            'BEGIN{getline; FPAT=""; print NF,$2; getline; print NF,$2}',
            "2 42\n2 zz\n",
            "a1,b42\n11 zz\n",
            "-v",
            "FPAT=[0-9]+",
        ),
        "challenge_rebuild": _check(
            'BEGIN{FPAT="[0-9]+"; OFS=":"}{$2="z"; print $0,NF}', "12:z:2\n", "x12,y34\n"
        ),
        "challenge_invalid": _check('BEGIN{FPAT="["; print 1}', "", code=1),
    }


def _quote_checks():
    return {
        "control_normal": _check('BEGIN{print "a","b",3}', "a b 3\n"),
        "control_minimal": _check('BEGIN{print "a","b,c",3}', 'a,"b,c",3\n', "", "-o", "csv"),
        "control_invalid": _check("BEGIN{print 1}", "", "", "-o", "csv quoteall=no", code=1),
        "control_missing": _check("BEGIN{print 1}", "", "", "-o", "csv quoteall=", code=1),
        "challenge_csv": _check('BEGIN{OUTPUTMODE="csv quoteall"; print "a","",3}', '"a","","3"\n'),
        "challenge_raw": _check("{print}", "a,  b\n", "a,  b\n", "-o", "csv quoteall"),
        "challenge_tsv": _check(
            'BEGIN{print "a","b",OUTPUTMODE}',
            '"a"\t"b"\t"tsv quoteall"\n',
            "",
            "-o",
            "tsv quoteall=true",
        ),
        "challenge_separator": _check(
            'BEGIN{print OUTPUTMODE,"a界b",1}',
            '"csv separator=界 quoteall"界"a界b"界"1"\n',
            "",
            "-o",
            "csv quoteall separator=界",
        ),
        "challenge_escaping": _check(
            r'BEGIN{OUTPUTMODE="csv quoteall"; print "x\"y","a\nb","ü"}', '"x""y","a\nb","ü"\n'
        ),
        "challenge_rebuild": _check(
            r'{$2="x,y"; printf "%s\n",$0; NF=3; print}',
            '"a","x,y"\n"a","x,y",""\n',
            "a b\n",
            "-o",
            "csv quoteall",
        ),
        "challenge_disabled": _check(
            'BEGIN{print OUTPUTMODE,"a,b"; OUTPUTMODE=""; print "a","b"}',
            'csv,"a,b"\na b\n',
            "",
            "-o",
            "csv quoteall=false",
        ),
        "challenge_switch": _check(
            'BEGIN{OUTPUTMODE="csv quoteall"; print "a","b"; OUTPUTMODE="csv"; print "a","b"}',
            '"a","b"\na,b\n',
        ),
    }


def _fields_checks():
    return {
        "control_space": _check('{print NF,"[" $1 "]"}', "2 [a]\n0 []\n", " a   b \n\n"),
        "control_empty_string": _check('BEGIN{print split("a界b",a,""),a[2]}', "3 界\n"),
        "control_empty_input": _check('BEGIN{print split("",a,//),split("",a,"")}', "0 0\n"),
        "control_nullable": _check('BEGIN{print split("abc",a,/z*/),a[1]}', "1 abc\n"),
        "control_empty_separator": _check('BEGIN{print split("a界b",a,//),a[2]}', "3 界\n"),
        "control_regex": _check('BEGIN{FS="x*"}{print NF,$1,$2}', "2 ab cd\n", "abxxcd\n"),
        "control_paragraph": _check('BEGIN{RS=""; FS=":+"}{print NF}', "3\n", "a:b\nc:d\n"),
        "challenge_snapshot": _check(
            'BEGIN{FS=":"} NR==1{FS=","} {print NF,$1,$2}', "2 a b\n2 c d\n", "a:b\nc,d\n"
        ),
        "challenge_regex": _check(
            'BEGIN{FS=":+"}{FS=",+"; print NF,$2; print split($0,a),a[2]}',
            "2 b,c\n2 c\n",
            "a::b,c\n",
        ),
        "challenge_getline": _check(
            'BEGIN{FS=":"; getline; FS=" "; print NF,$2}', "2 23\n", "x:23\n"
        ),
        "challenge_assigned": _check('BEGIN{FS=":"; $0="a:b"; FS=" "; print NF,$2}', "2 b\n"),
        "challenge_trailing": _check(
            'BEGIN{FS=":+"}{print NF,$2,"[" $3 "]"}', "3 a []\n", ":a::\n"
        ),
        "challenge_split": _check(
            'BEGIN{n=split("a---b-",a,/-+/); print n,(3 in a),a[2]}', "3 1 b\n"
        ),
        "challenge_paragraph": _check(
            'BEGIN{RS=""; FS="界"}{print NF,$2,$3}', "4 b c\n", "a界b\nc界d\n"
        ),
    }


def _sub_checks():
    return {
        "control_first": _check('BEGIN{s="aa"; n=sub(/a/,"<&>",s); print n,s}', "1 <a>a\n"),
        "control_write": _check(
            'BEGIN{OFS=":"}{n=gsub(/b/,"B",$2); print n,$0}', "2:a:BB\n", "a   bb\n"
        ),
        "control_side_effect": _check(
            'BEGIN{a[1]="aa"; i=1; n=gsub(/a/,"X",a[i++]); print n,i,a[1]}', "2 2 XX\n"
        ),
        "control_zero_width": _check('BEGIN{s="é日"; n=gsub(//,"-",s); print n,s}', "3 -é-日-\n"),
        "control_ampersand": _check(
            'BEGIN{s="A"; sub(/A/,$0,s)} {s="A"; sub(/A/,$0,s); print s}', "&A\n", "\\&&\n"
        ),
        "challenge_nf_sub": _check(
            '{n=sub(/zz/,"1",NF); print n,NF,"[" $0 "]"}', "0 2 [alpha   beta]\n", "alpha   beta\n"
        ),
        "control_nf_sub": _check(
            '{n=sub(/2/,"1",NF); print n,NF,"[" $0 "]"}', "1 1 [alpha]\n", "alpha   beta\n"
        ),
        "challenge_nf_gsub": _check(
            '{n=gsub(/zz/,"1",NF); print n,NF,"[" $0 "]"}', "0 2 [alpha   beta]\n", "alpha   beta\n"
        ),
        "control_nf_gsub": _check(
            '{n=gsub(/2/,"1",NF); print n,NF,"[" $0 "]"}', "1 1 [alpha]\n", "alpha   beta\n"
        ),
        "control_same_nf": _check(
            '{print gsub(/2/,"2",NF),NF,"[" $0 "]"}', "1 2 [alpha beta]\n", "alpha   beta\n"
        ),
        "challenge_nested_nf": _check(
            '{n=sub(/zz/,"1",NF)+gsub(/zz/,"1",NF); print n,(NF<10),"[" $0 "]"}',
            "0 1 [alpha   beta]\n",
            "alpha   beta\n",
        ),
        "challenge_spacing": _check(
            '{n=sub(/z/,"X",$2); print n,"[" $0 "]"}', "0 [  a    b]\n", "  a    b\n"
        ),
        "challenge_missing": _check('{n=gsub(/z/,"X",$8); print n,NF}', "0 2\n", "a b\n"),
        "challenge_type": _check('BEGIN{x=12; n=sub(/z/,"",x); print n,(x<2)}', "0 0\n"),
        "challenge_array_type": _check(
            'BEGIN{a[4]=12; n=gsub(/x/,"",a[4]); print n,(a[4]<2)}', "0 0\n"
        ),
        "challenge_slash": _check(
            '{s="xx"; n=gsub(/x/,$0,s); print n,s}', "2 a\\ba\\b\n", "a\\\\b\n"
        ),
        "challenge_mixed": _check(
            '{s="a"; n=sub(/a/,$0,s); print n,s}', "1 \\z&aa\\\n", "\\z\\&&&\\\n"
        ),
    }


def _arrays_checks():
    return {
        "control_separators": _check(
            'BEGIN{n=split("a.b",a,"."); m=split("a.b",b,/./); print n,m,a[2]}', "2 4 b\n"
        ),
        "control_values": _check(
            'BEGIN{n=split("02:10",a,":"); print n,(a[1]<a[2]),a[1]}', "2 1 02\n"
        ),
        "control_index": _check("BEGIN{a[1]=7;a[2]=8;delete a[1]; print length(a),a[2]}", "1 8\n"),
        "challenge_stale": _check(
            'BEGIN{a["z"]=7;a[9]=42;n=split("x:y",a,":"); print n,length(a),("z" in a)}', "2 2 0\n"
        ),
        "challenge_empty": _check('BEGIN{a["a"]=1; n=split("",a); print n,length(a)}', "0 0\n"),
        "challenge_alias": _check(
            'function f(x,y){split(x["src"],y,":"); print length(x),x[2]} function g(a){f(a,a)} BEGIN{b["src"]="x:y"; c[1]=1; g(b); print b[1],length(c)}',
            "2 y\nx 1\n",
        ),
        "challenge_all": _check(
            'function wipe(x){delete x} BEGIN{a["k"]=1; a[30]=1; wipe(a); print length(a)}', "0\n"
        ),
        "challenge_composite": _check(
            'BEGIN{SUBSEP=":"; a["a",3]=1;a[0]=4;delete a["a",3];print length(a),(0 in a)}', "1 1\n"
        ),
        "challenge_key": _check(
            'BEGIN{a["01"]=1; a[1]=2; delete a["01"]; print (1 in a),("01" in a)}', "1 0\n"
        ),
    }


_CHECKS = {
    CAPTURES: _captures_checks,
    FPAT: _fpat_checks,
    QUOTE: _quote_checks,
    FIELDS: _fields_checks,
    SUB: _sub_checks,
    ARRAYS: _arrays_checks,
}


def probes(case: str) -> dict[str, tuple[list[str], bytes, int, bytes]]:
    return _CHECKS[case]()


MUTATIONS = {
    CAPTURES: (_VM, "size = utf8.RuneCountInString(s[lo:hi])", "size = hi-lo", "challenge_utf8"),
    FPAT: (
        _IO,
        "case p.savedPattern != nil:",
        "case p.activePattern != nil && p.savedPattern != nil:",
        "challenge_fs",
    ),
    QUOTE: (
        _IO,
        "row.WriteRune(p.csvOutputConfig.Separator)",
        "row.WriteByte(',')",
        "challenge_tsv",
    ),
    FIELDS: (*_BUGS[FIELDS][1], "challenge_trailing"),
    SUB: (*_BUGS[SUB][0], "challenge_spacing"),
    ARRAYS: (*_BUGS[ARRAYS][0], "challenge_stale"),
}

# A representative test for each public issue, deliberately using only the pre-existing API.
_REPRODUCERS = {
    CAPTURES: "challenge_groups",
    FPAT: "challenge_snapshot",
    QUOTE: "challenge_csv",
    FIELDS: "challenge_snapshot",
    SUB: "challenge_spacing",
    ARRAYS: "challenge_alias",
}


def add_tests(case: str, work: Path) -> None:
    args, data, _, expected = probes(case)[_REPRODUCERS[case]]
    source = f"""package interp_test

import (
    "strings"
    "testing"
    "github.com/benhoyt/goawk/interp"
)

func TestRegression(t *testing.T) {{
    var out strings.Builder
    err := interp.Exec({json.dumps(args[0])}, " ", strings.NewReader({json.dumps(data.decode())}), &out)
    if err != nil {{ t.Fatalf("execution failed: %v", err) }}
    if out.String() != {json.dumps(expected.decode())} {{ t.Errorf("unexpected output %q", out.String()) }}
}}
"""
    (work / "interp/regression_test.go").write_text(source)


DESCRIPTIONS = {
    CAPTURES: {
        "control_two": "Ordinary matching preserves position and length",
        "control_scalar": "Scalar capture destinations are rejected",
        "control_expression": "Capture destinations must name an array",
        "challenge_groups": "Full match and numbered groups populate the array",
        "challenge_metadata": "Runtime patterns respect custom subscript separators",
        "challenge_utf8": "Character mode counts Unicode capture positions and lengths",
        "challenge_bytes": "Default mode measures captures in bytes",
        "challenge_optional": "Unmatched groups differ from participating empty groups",
        "challenge_clear": "Every call clears stale captures, including misses",
        "challenge_parameter": "Function array arguments receive longest matching captures",
    },
    FPAT: {
        "control_default": "Plain input retains whitespace field splitting",
        "control_csv": "Quoted CSV input takes precedence over field patterns",
        "control_split": "Explicit splitting still uses the active separator",
        "challenge_longest": "Longest field matches preserve numeric string behavior",
        "challenge_empty": "Zero-width matches do not create fields",
        "challenge_snapshot": "Pattern changes apply only to subsequent records",
        "challenge_fs": "Separator assignment deactivates patterns without changing previous records",
        "challenge_getline": "Explicit record reads snapshot command-line field patterns",
        "challenge_rebuild": "Updating extracted fields reconstructs the record correctly",
        "challenge_invalid": "Invalid patterns fail immediately on assignment",
    },
    QUOTE: {
        "control_normal": "Ordinary print formatting remains unchanged",
        "control_minimal": "Default CSV output still quotes selectively",
        "control_invalid": "Unsupported quoting option values are rejected",
        "control_missing": "Explicitly empty quoting option values are rejected",
        "challenge_csv": "Forced quoting includes empty and numeric fields",
        "challenge_raw": "Bare print preserves the unmodified input record",
        "challenge_tsv": "TSV output quotes every field when enabled",
        "challenge_separator": "Canonical settings retain custom Unicode separators",
        "challenge_escaping": "Embedded quotes and line breaks survive output",
        "challenge_rebuild": "Field and field-count writes rebuild quoted records",
        "challenge_disabled": "Explicitly disabled quoting retains minimal formatting",
        "challenge_switch": "Runtime mode changes reset forced quoting",
    },
    FIELDS: {
        "control_space": "Whitespace and blank record behavior remains intact",
        "control_empty_string": "Empty string separators split into Unicode characters",
        "control_empty_input": "Empty input has no fields with empty separators",
        "control_nullable": "Nullable nonempty patterns ignore zero-width matches",
        "control_empty_separator": "Empty separators split into Unicode characters",
        "control_regex": "Zero-width separator matches do not split fields",
        "control_paragraph": "Multicharacter regexes preserve embedded paragraph newlines",
        "challenge_snapshot": "Separator changes respect already acquired records",
        "challenge_regex": "Lazy record splitting retains the compiled separator",
        "challenge_getline": "Explicit reads capture the current field separator",
        "challenge_assigned": "Assigned records retain their original separator",
        "challenge_trailing": "Regex record splitting retains empty boundary fields",
        "challenge_split": "Explicit regex splitting keeps trailing empty entries",
        "challenge_paragraph": "Unicode separators split paragraph fields across newlines",
    },
    SUB: {
        "control_first": "Single substitution changes only the first match",
        "control_write": "Successful field substitutions rebuild the containing record",
        "control_side_effect": "Array target indices are evaluated exactly once",
        "control_zero_width": "Empty matches respect Unicode character boundaries",
        "control_ampersand": "Escaped and expanding ampersands coexist in replacements",
        "challenge_nf_sub": "sub on NF, miss preserves the exact record",
        "control_nf_sub": "sub on NF, hit updates field count and record",
        "challenge_nf_gsub": "gsub on NF, miss preserves the exact record",
        "control_nf_gsub": "gsub on NF, hit updates field count and record",
        "control_same_nf": "Successful same-value substitutions still rebuild the record",
        "challenge_nested_nf": "Repeated misses preserve field count type and spacing",
        "challenge_spacing": "Unmatched field substitutions preserve original spacing",
        "challenge_missing": "Missing field substitutions do not extend records",
        "challenge_type": "Unmatched scalar substitutions preserve numeric type",
        "challenge_array_type": "Unmatched array substitutions preserve numeric type",
        "challenge_slash": "Escaped backslashes collapse without an ampersand",
        "challenge_mixed": "Unknown escapes and trailing backslashes remain literal",
    },
    ARRAYS: {
        "control_separators": "Literal and regex separators retain distinct meanings",
        "control_values": "Split values preserve numeric and string semantics",
        "control_index": "Deleting one numeric key preserves its neighbors",
        "challenge_stale": "Splitting clears stale numeric and textual keys",
        "challenge_empty": "Empty split input clears previous entries",
        "challenge_alias": "Nested aliases read the source before replacement",
        "challenge_all": "Whole-array deletion removes every caller key",
        "challenge_composite": "Composite key deletion preserves unrelated entries",
        "challenge_key": "Deletion distinguishes leading zeros in string keys",
    },
}
