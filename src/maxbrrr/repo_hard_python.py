"""Hard Python repository jobs. All candidate imports run only in the sandbox."""

import json
from pathlib import Path
from textwrap import dedent

from .domain import digest

_USAGE = "repo-py-split-usage"
_PROM = "repo-py-prom-labels"
_BUSY = "repo-py-occupancy"
_BOUND = "repo-py-pass-bounds"
_PAIR = "repo-py-seed-pairs"
_GPU = "repo-py-gpu-snapshot"

_MODULES = {
    _USAGE: ("stream",),
    _PROM: ("telemetry",),
    _BUSY: ("parallel", "intervals"),
    _BOUND: ("quality", "efficiency"),
    _PAIR: ("repeats", "quality"),
    _GPU: ("inventory", "domain"),
}

CASES = {
    _USAGE: """Repair split usage accounting in the OpenAI streaming client.
A completion can end with multiple usage-only frames. Group snapshots by payload epoch
(number of nonempty payload deltas seen, including the current event). Reasoning,
content and tool payloads all advance the epoch. Empty deltas, finish and usage do not.
Within an epoch non-null total_tokens, completion_tokens and each individual
completion_tokens_details counter already tracked must agree with previous observations
of that counter in this epoch. Null or absent fields leave evidence intact.
Check total_tokens == prompt_tokens + completion_tokens whenever all three are known,
in any order. The prompt count is global. If first reported late, it must agree
with ALL earlier complete total/completion pairs. These pairs must imply the same
nonnegative prompt count even if no prompt count arrives. A later total may increase
but never decrease across epochs. Never synthesize missing counts. Keep previous
checks, including stale-output removal, cancellation and server-error handling.
Return invalid_usage for all such inconsistencies and withhold rates on failure.
Expose the last epoch's observed total via Response.metrics['total_tokens'] on
successful streams, or None if absent/stale. Do not mix earlier totals with later
output. Example: prompt 2 and completion 3 followed by total 6 at the same epoch
must fail, even across a finish frame.""",
    _PROM: r"""Fix false counter resets and incorrect position extraction in telemetry._prom.
Prometheus label order, spacing and optional trailing comma are not identity.
Compare the complete set of parsed labels across scrapes, including extra labels on
NInfer execution durations. Label names match [A-Za-z_][A-Za-z_0-9]*. Allow spaces
and tabs around separators and '='. Values are double quoted. Decode only \\, \"
and \n escapes. Commas, braces and equals inside quotes are data. Ignore malformed
label sets (including duplicates and unknown escapes) without touching series.
Absent braces and an empty set are equivalent. Keep series values opaque strings
or None. No raw labels in returned metrics. Preserve duplicate sample and changed
identity suppression across scrapes, independently per output metric. Use actual
parsed position/kind labels for the existing vLLM and NInfer positional metrics
and NInfer execution durations. Positions remain one or two ASCII digits, keeping
leading zeros. Only prefill and decode are valid execution kinds. A position in
another label's value is never a label. Keep numeric, gauge and rate behavior.""",
    _BUSY: """Repair parallel.annotate for out-of-order, nested HTTP lifetimes.
Keep the return value as peak overlapping raw requests. Consider only queue keys.
Treat spans as [begin,end), ignoring zero length, and reject negative duration or
non-finite endpoints with ValueError before mutating ANY attempt. Leave input
lists intact. Record per-job first dispatch and last completion as extrema relative
to start, raw request count and dispatch_i_s/complete_i_s in (begin,end) order.
Keep client_overlap_s as union time shared with any peer. Count distinct OTHER jobs
at first dispatch for foreground peers_at_dispatch, even if no useful event was
observed. Preserve useful_s behavior.
Add client_alone_s and client_crowded_s, each measuring union seconds for this job
when respectively zero or at least TWO other jobs are active. Also add
client_peer_seconds (integral of distinct active peer count over this job's union).
Never double-count overlapping spans of the same job. Re-annotation replaces all
derived metrics including stale indexed ones, retaining unrelated metrics. Jobs
without positive spans have no derived metrics. In parallel.summary add exactly one
line 'Peer seconds P / active A' where P sums client_peer_seconds and A sums alone
plus overlap across jobs, both formatted to three decimals. Use 'Peer seconds —'
for empty or incomplete evidence. Leave the existing table intact.""",
    _BOUND: """Implement pass-at-k uncertainty bounds in quality.outcomes and
efficiency.summary. Opt in via Run.settings['pass_k'] (positive integer, never bool).
Append the same single line in each: 'P@K L..U (E/T cases)' substituting decimal K,
eligible E, total T, and L/U as percentages with two decimal places. For zero eligible
cases print 'P@K unavailable (0/T cases)'. Omit on absent setting; reject invalid
settings with ValueError. Retain all other output.
Group by case excluding attempts with 'context' in flags. Count every remaining
case once in T. A case is eligible if trials are unique, exactly 1..n in any order,
n >= K and all attempts share one nonempty fixture. For each eligible case compute
the probability of at least one pass drawing K distinct trials uniformly without
replacement. Use planned attempts, including pending, errors and interruptions.
Lower treats unresolved as failures and upper treats them as successes. Average
case probabilities equally, never pool trials or average rounded percentages.
Example: one pass, one fail and one pending trial at K=2 gives
'P@2 66.67%..100.00% (1/1 cases)'. Do not change first-attempt or family scores.""",
    _PAIR: """Add a seed join to repeats.render for two validated groups other than
journey-v1. Retain validation, positional notices and per-side summaries unchanged.
Append one line 'Seed pairs P/N · both B · neither F · gained G · lost L · unknown U'
with integer counts, then one line per distinct planned case in lexicographic order
'Seed case CASE · both B · neither F · gained G · lost L · unknown U'.
N is the planned repeats per side. Pair by requested integer seed in 0..MAX_SEED,
including zero, only if unique within EACH side and both runs have the same
nonempty string input_digest evidence. Count multiplicity before checking digests.
Exclude interrupted or conflicted runs from pairing. No positional fallback.
For each paired seed compare attempts by key across all trials. Both and neither
mean pass/pass and fail/fail. Gained and lost are changes from A to B. Unknown
includes any unresolved pair plus one per planned attempt for each of the N-P
unpaired slots. Never discard a whole otherwise valid pair for an attempt error.
Call quality.paired as before wherever already used. No new lines for a one-sided
report or journey-v1. The input lists and runs must remain unchanged.""",
    _GPU: """Support nested server snapshot version 2 in inventory.attach while
preserving flat v1. A v2 object has exactly inventory_version (integer 2),
captured_at, host and gpus. host is an object containing only valid v1 fields
except inventory_version, captured_at, gpu_count and any gpu_* fields. gpus is a
list of GPU objects with required integer index (never bool), optional GPU_FIELDS
entries using v1 values including explicit nulls, and no other keys. Indices must
form a permutation of 0..n-1. Retain the supplied index even if records are shuffled.
Normalize to flat v1 (gpu_count from length, gpu_INDEX_FIELD keys for supplied
fields only), validate all fields with existing rules, then attach as usual.
server_digest must equal digest of the normalized v1 mapping. Expose a distinct
server_source 'operator_snapshot_v2'. Keep server_ prefixes, normal dimensions,
dynamic exclusions, privacy checks and report support. Do not widen the flat v1
allowlist. Reject duplicate JSON keys at ANY depth in either version, including
equal values. Every invalid snapshot must raise ValueError and leave the client
unchanged. No file rewrites.""",
}
for _case, _modules in _MODULES.items():
    CASES[_case] += (
        "\nOnly edit production modules under src/maxbrrr/ listed here: "
        + ", ".join(name + ".py" for name in _modules)
        + ". Preserve public APIs."
    )


def prepare(case: str, work: Path) -> None:
    if case not in CASES or not (work / "src/maxbrrr").is_dir():
        raise ValueError("Invalid snapshot")


def allowed(case: str, path: str) -> bool:
    return path in {f"src/maxbrrr/{name}.py" for name in _MODULES[case]} or (
        Path(path).parent == Path("tests") and Path(path).match("test_*.py")
    )


def _replace(path: Path, before: str, after: str):
    original = path.read_text()
    if original.count(before) != 1:
        raise ValueError("Incompatible reference source")
    path.write_text(original.replace(before, after))


def _usage(root: Path):
    path = root / "stream.py"
    _replace(
        path,
        "self.aligned = True",
        """self.aligned = True
        self.last_total = self.total_at = self.implied_prompt = None""",
    )
    _replace(
        path,
        "            previous = self.counts[key]",
        """            previous = self.counts[key]
            if key in {"output_tokens","accepted_prediction_tokens","rejected_prediction_tokens","reasoning_tokens"} and self.observed_at.get(key) == n and current != previous:
                raise _Failure("invalid_usage")""",
    )
    _replace(
        path,
        '        inputs, outputs = self.counts["input_tokens"], counts["output_tokens"]',
        """        inputs, outputs = self.counts["input_tokens"], counts["output_tokens"]
        if total is not None:
            if self.last_total is not None and (total < self.last_total or (self.total_at == n and total != self.last_total)):
                raise _Failure("invalid_usage")
            self.last_total, self.total_at = total, n
        if self.total_at == n and self.observed_at.get("output_tokens") == n:
            implied = self.last_total - self.counts["output_tokens"]
            if implied < 0 or self.implied_prompt not in (None, implied):
                raise _Failure("invalid_usage")
            self.implied_prompt = implied
        if inputs is not None and self.implied_prompt not in (None, inputs):
            raise _Failure("invalid_usage")""",
    )
    _replace(
        path,
        "        result.metrics.update(self.counts)",
        """        result.metrics.update(self.counts)
        result.metrics["total_tokens"] = self.last_total if self.total_at == len(self.times) else None""",
    )


def _prom(root: Path):
    path = root / "telemetry.py"
    _replace(
        path,
        "def _prom(",
        r"""def _labels(raw):
    labels = {}
    rest = (raw or "").strip(" \t")
    while rest:
        token = re.match(r'([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*("(?:[^"\\]|\\["\\n])*")[ \t]*(?:,|$)',rest)
        if not token or token[1] in labels:
            return None
        try:
            labels[token[1]] = json.loads(token[2],strict=False)
        except ValueError:
            return None
        rest = rest[token.end():].lstrip(" \t")
    return labels


def _prom(""",
    )
    data = path.read_text()
    start = data.index("        name, labels, raw = match.groups()")
    end = data.index("        if key:\n", start)
    _replace(
        path,
        data[start:end],
        """        name, raw_labels, raw = match.groups()
        labels = _labels(raw_labels)
        if labels is None:
            continue
        key = names.get(name)
        kind = labels.get("kind")
        if engine == "ninfer" and name == "ninfer_execution_elapsed_seconds_total" and kind in ("prefill","decode"):
            key = "execution_" + kind + "_s"
        pos = labels.get("position","")
        if re.fullmatch("[0-9]{1,2}",pos):
            if engine == "vllm":
                for metric in ("draft","accepted","verified"):
                    if name == f"vllm:spec_decode_num_{metric}_tokens_per_pos_total":
                        key = ("drafted" if metric == "draft" else metric) + "_pos_" + pos
            if engine == "ninfer" and name == "ninfer_spec_decode_position_tokens_total" and kind in ("attempted","accepted"):
                key = kind + "_pos_" + pos
""",
    )
    _replace(path, 'identity = labels or ""', "identity = json.dumps(labels,sort_keys=True)")


def _busy(root: Path):
    path = root / "parallel.py"
    source = path.read_text()
    start = source.index("    for a in queue:", source.index("def annotate("))
    end = source.index("    events = sorted(", start)
    _replace(
        path,
        source[start:end],
        """    import math,re
    selected = {a.key: spans.get(a.key,[]) for a in queue}
    if any(not (math.isfinite(x) and math.isfinite(y) and x <= y)
           for rows in selected.values() for x,y in rows):
        raise ValueError("invalid span")
    spans = {key:sorted((x,y) for x,y in group if x < y) for key,group in selected.items()}
    points = sorted({t for group in spans.values() for pair in group for t in pair})
    def live(t):
        return {key for key,group in spans.items() if any(x<=t<y for x,y in group)}
    segments = [(right-left,live(left)) for left,right in zip(points,points[1:])]
    for a in queue:
        for key in list(a.metrics):
            if key in {"requests","first_request_s","last_request_s","useful_s","peers_at_dispatch",
                       "client_alone_s","client_peer_seconds","client_crowded_s","client_overlap_s"} or re.fullmatch("(dispatch|complete)_[0-9]+_s",key):
                del a.metrics[key]
        own = spans[a.key]
        if not own:
            continue
        first = own[0][0]
        a.metrics.update(first_request_s=first-start, last_request_s=max(y for x,y in own)-start, requests=len(own))
        for i,(x,y) in enumerate(own):
            a.metrics[f"dispatch_{i}_s"] = x-start
            a.metrics[f"complete_{i}_s"] = y-start
        bins = [(dt,len(keys)-1) for dt,keys in segments if a.key in keys]
        a.metrics.update(client_alone_s=sum(dt for dt,k in bins if k==0),
                         client_crowded_s=sum(dt for dt,k in bins if k>=2),
                         client_overlap_s=sum(dt for dt,k in bins if k>0),
                         client_peer_seconds=sum(dt*k for dt,k in bins))
        if "foreground" in a.flags:
            event = a.metrics.get("tool_s" if a.case=="tool" else "visible_s")
            a.metrics["useful_s"]=event
            a.metrics["peers_at_dispatch"]=len(live(first))-1
""",
    )
    _replace(
        path,
        "    valid = valid_queue(r)",
        """    if r.attempts and all(a.metrics.get(k) is not None for a in r.attempts for k in ("client_peer_seconds","client_alone_s","client_overlap_s")):
        peers = sum(a.metrics["client_peer_seconds"] for a in r.attempts)
        active = sum(a.metrics["client_alone_s"]+a.metrics["client_overlap_s"] for a in r.attempts)
        out.append(f"Peer seconds {peers:.3f} / active {active:.3f}")
    else:
        out.append("Peer seconds —")
    valid = valid_queue(r)""",
    )


def _bounds(root: Path):
    path = root / "quality.py"
    _replace(
        path,
        "def outcomes(r: Run) -> str:",
        """def bounds(r):
    from math import comb
    if "pass_k" not in r.settings:
        return []
    k=r.settings["pass_k"]
    if type(k) is not int or k < 1:
        raise ValueError("invalid k")
    groups=defaultdict(list)
    for a in r.attempts:
        if "context" not in a.flags:
            groups[a.case].append(a)
    results=[]
    for group in groups.values():
        n=len(group)
        if n<k or sorted(a.trial for a in group)!=list(range(1,n+1)):
            continue
        if not group[0].fixture or len({a.fixture for a in group})!=1:
            continue
        denom=comb(n,k)
        no_pass=sum(a.status!="pass" for a in group)
        fails=sum(a.status=="fail" for a in group)
        results.append(tuple((denom-comb(count,k))/denom for count in (no_pass,fails)))
    values="unavailable"
    if results:
        values="..".join(f"{sum(pair[i] for pair in results)/len(results):.2%}" for i in range(2))
    return [f"P@{k} {values} ({len(results)}/{len(groups)} cases)"]


def outcomes(r: Run) -> str:""",
    )
    _replace(
        path,
        '    return "\\n".join(out)\n\n\ndef wall_change',
        '    return "\\n".join(out + bounds(r))\n\n\ndef wall_change',
    )
    _replace(
        root / "efficiency.py",
        '    return "\\n".join(out)\n\n\ndef paired',
        '    from .quality import bounds\n    return "\\n".join(out + bounds(r))\n\n\ndef paired',
    )


def _pairs(root: Path):
    path = root / "repeats.py"
    _replace(
        path,
        "def render(groups:",
        """def seed_pairs(a,b,n):
    def index(runs):
        by_seed=defaultdict(list)
        for r in runs:
            seed=r.settings.get("seed")
            if type(seed) is int and 0<=seed<=MAX_SEED:
                by_seed[seed].append(r)
        return {s:g[0] for s,g in by_seed.items() if len(g)==1 and not g[0].conflicts and not g[0].interrupted}
    left,right=index(a),index(b)
    cases=Counter(t.case for t in a[0].attempts)
    counters = {case: Counter(unknown=n*amount) for case,amount in cases.items()}
    paired=0
    for s in left.keys() & right.keys():
        digest=left[s].evidence.get("input_digest")
        if not isinstance(digest,str) or not digest or digest!=right[s].evidence.get("input_digest"):
            continue
        paired+=1
        other={t.key:t for t in right[s].attempts}
        for t in left[s].attempts:
            verdict={("pass","pass"):"both",("fail","fail"):"neither",("fail","pass"):"gained",("pass","fail"):"lost"}.get((t.status,other[t.key].status))
            if verdict:
                counters[t.case][verdict]+=1
                counters[t.case]["unknown"]-=1
    def line(label,counts):
        return label+"".join(f" · {k} {counts[k]}" for k in ("both","neither","gained","lost","unknown"))
    return [line(f"Seed pairs {paired}/{n}",sum(counters.values(),Counter()))]+[line("Seed case "+case,counters[case]) for case in sorted(cases)]


def render(groups:""",
    )
    _replace(
        path,
        '        out.extend(["", *summarize(side, group, n)])',
        """        out.extend(["", *summarize(side, group, n)])
    if len(groups)==2 and groups[0][0].protocol!="journey-v1":
        out.extend(seed_pairs(groups[0],groups[1],n))""",
    )


def _gpu(root: Path):
    path = root / "inventory.py"
    _replace(
        path,
        "        raw = json.loads(spec.read_bytes())",
        """        def unique(pairs):
            obj=dict(pairs)
            if len(obj)!=len(pairs):
                raise ValueError("duplicate key")
            return obj
        raw=json.loads(spec.read_bytes(),object_pairs_hook=unique)
        v2=isinstance(raw,dict) and type(raw.get("inventory_version")) is int and raw["inventory_version"]==2
        if v2:
            if set(raw)!={"inventory_version","captured_at","host","gpus"} or not isinstance(raw["host"],dict) or not isinstance(raw["gpus"],list):
                raise ValueError("bad snapshot")
            host=raw["host"]
            if any(k in {"captured_at","inventory_version"} or k.startswith("gpu_") for k in host):
                raise ValueError("bad host")
            count=len(raw["gpus"])
            flat=dict(host,inventory_version=1,captured_at=raw["captured_at"],gpu_count=count)
            seen=set()
            for item in raw["gpus"]:
                if not isinstance(item,dict) or set(item)-{"index",*GPU_FIELDS}:
                    raise ValueError("bad gpu")
                idx=item.get("index")
                if type(idx) is not int or not 0<=idx<count or idx in seen:
                    raise ValueError("bad index")
                seen.add(idx)
                for key in item.keys()-{"index"}:
                    flat[f"gpu_{idx}_{key}"]=item[key]
            raw=flat""",
    )
    _replace(
        path,
        'client["server_source"] = "operator_snapshot"',
        'client["server_source"] = "operator_snapshot_v2" if v2 else "operator_snapshot"',
    )


def solve(case: str, work: Path) -> None:
    {_USAGE: _usage, _PROM: _prom, _BUSY: _busy, _BOUND: _bounds, _PAIR: _pairs, _GPU: _gpu}[case](
        work / "src/maxbrrr"
    )


MUTATIONS = {
    _USAGE: (
        "src/maxbrrr/stream.py",
        "total < self.last_total",
        "False",
        "challenge_regression",
    ),
    _PROM: (
        "src/maxbrrr/telemetry.py",
        "sort_keys=True",
        "sort_keys=False",
        "challenge_reorder",
    ),
    _BUSY: ("src/maxbrrr/parallel.py", "if k>=2", "if k>=1", "challenge_nested"),
    _BOUND: (
        "src/maxbrrr/quality.py",
        "if n<k or sorted",
        "if n<k or False and sorted",
        "challenge_gap",
    ),
    _PAIR: (
        "src/maxbrrr/repeats.py",
        "0<=seed<=MAX_SEED",
        "0<seed<=MAX_SEED",
        "challenge_reorder",
    ),
    _GPU: (
        "src/maxbrrr/inventory.py",
        'flat[f"gpu_{idx}_{key}"]',
        'flat[f"gpu_{len(seen)-1}_{key}"]',
        "challenge_permutation",
    ),
}

# These drivers contain no answers. Use public APIs over JSON inputs, with
# simulated streams and scratch files. Expected values stay on the controller.
_STREAM_DRIVER = r"""
import asyncio
import httpx
from maxbrrr.stream import stream

def run(data):
    events,mode=data
    rows=[]
    for item in events:
        if isinstance(item,str):
            if item=="finish":
                row={"choices":[{"finish_reason":"stop","delta":{}}]}
            else:
                delta={"content":"x"} if item=="text" else {"reasoning_content":"r"}
                if item=="tool":
                    delta={"tool_calls":[{"index":0,"function":{"name":"f","arguments":"{}"}}]}
                row={"choices":[{"delta":delta}]}
        else:
            row={"usage":item}
        rows.append("data: "+json.dumps(row)+"\n\n")
    content="".join(rows)+"data: [DONE]\n\n"

    async def get():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200,content=content))) as client:
            return await stream(client,"http://example.test/v1",{})
    r=asyncio.run(get())
    if r.error:
        return [r.error,all(r.metrics.get(k) is None for k in ("e2e_tps","server_tps","decode_tps","estimated_tps"))]
    return [r.metrics.get(k) for k in mode]
"""

_PROM_DRIVER = """
from maxbrrr.telemetry import _prom

def run(data):
    engine,rows=data
    series={}
    return [_prom(engine,row.encode(),series) for row in rows]
"""

_RECORDS = """
from maxbrrr.domain import Attempt,Run

def record(attempts,**settings):
    return Run(profile="p",engine="e",model="m",protocol="full-v1",evaluator="v",
               settings=settings,attempts=attempts)
"""

_BUSY_DRIVER = (
    _RECORDS
    + """
from maxbrrr.parallel import annotate,summary

def run(data):
    mode,spans=data
    queue=[Attempt(case=x) for x in "abc"]
    queue[0].flags=["foreground"]
    if mode!="missing_event":
        queue[0].metrics["visible_s"]=2
    if mode=="replace":
        annotate(queue,{"a.1":[(10,11),(12,13)],"b.1":[(9,13)]},9)
    original=json.dumps(spans)
    saved=[dict(a.metrics) for a in queue]
    try:
        peak=annotate(queue,{k+".1":v for k,v in spans.items()},10)
    except ValueError:
        return ["invalid",saved==[a.metrics for a in queue]]
    if json.dumps(spans)!=original:
        return "modified"
    # Exact whole seconds compare equally for integer and floating-point accumulators.
    rows=[{k:int(v) if type(v) is float and v.is_integer() else v
           for k,v in a.metrics.items()} for a in queue]
    x=rows[0]
    if mode=="missing_event":
        return [x.get("peers_at_dispatch"),x.get("useful_s")]
    if mode=="legacy":
        return [peak,x["requests"],x["first_request_s"],x["last_request_s"],x["client_overlap_s"],x["peers_at_dispatch"],x["useful_s"]]
    if mode=="replace":
        return [x.get("dispatch_1_s"),x.get("visible_s"),rows[1],x.get("client_alone_s")]
    r=record(queue,concurrency=2)
    r.protocol="parallel-agent-v1"
    lines=[line for line in summary(r).splitlines() if line.startswith("Peer seconds")]
    names=["client_alone_s","client_overlap_s","client_crowded_s","client_peer_seconds"]
    return [peak,x.get("first_request_s"),x.get("last_request_s"),x.get("peers_at_dispatch"),
            x.get("dispatch_0_s"),x.get("complete_0_s"),x.get("requests"),
            [[m.get(k) for k in names] for m in rows if m],lines]
"""
)

_BOUND_DRIVER = (
    _RECORDS
    + """
from maxbrrr import efficiency,quality

def run(data):
    options,groups=data
    attempts=[]
    for case,rows in groups.items():
        for trial,code in enumerate(rows,1):
            t,status,fixture=(trial,code,"a") if isinstance(code,str) else code
            attempts.append(Attempt(case=case,trial=t,fixture=fixture,status=status,
                                    flags=["context"] if case=="ctx" else []))
    r=record(attempts,**options)
    result=[]
    for f in (quality.outcomes,efficiency.summary):
        try:
            text=f(r)
        except ValueError:
            result.append("invalid")
        else:
            if "First attempts passed" not in text and "## Reasoning efficiency" not in text:
                return "missing report"
            result.append([line for line in text.splitlines() if line.startswith("P@")])
    return result
"""
)

_PAIR_DRIVER = (
    _RECORDS
    + """
from maxbrrr.repeats import render

def run(data):
    n,protocol,groups=data
    def make(seed,digest,states,warning=""):
        attempts=[Attempt(case=case,trial=trial,status={"p":"pass","f":"fail","u":"error"}[state],
                  fixture=case) for (case,trial),state in zip([("z",1),("a",1),("a",2)],states,strict=True)]
        r=record(attempts,**({} if seed is None else {"seed":seed}))
        r.protocol=protocol
        r.evidence["input_digest"]=digest
        if warning=="conflict": r.conflicts.append("model")
        if warning=="interrupt": r.interrupted=True
        return r
    runs=[[make(*row) for row in group] for group in groups]
    def dump():
        return [[r.model_dump_json() for r in group] for group in runs]
    saved=dump()
    text=render(runs,n)
    if saved!=dump() or "## A" not in text or (len(runs)==2 and "## B" not in text):
        return "regression"
    return [line for line in text.splitlines() if line.startswith(("Seed pairs ","Seed case "))]
"""
)

_GPU_DRIVER = """
from maxbrrr import inventory
from pathlib import Path

def run(payload):
    value=payload if isinstance(payload,str) else json.dumps(payload)
    path=Path("snapshot.json")
    path.write_text(value)
    client={"inventory_version":1,"arch":"arm"}
    before=client.copy()
    try:
        result=inventory.attach(client,"http://example.test",path)
    except ValueError:
        return ["invalid",before==client,path.read_text()==value]
    dims=inventory.dimensions(result)
    report=inventory.report(result)
    return [result,path.read_text()==value,
            "server_gpu_0_name" in dims,"server_gpu_0_memory.free" in dims,
            "| gpu_0_name | — | Card0 |" in report]
"""

_DRIVERS = {
    _USAGE: _STREAM_DRIVER,
    _PROM: _PROM_DRIVER,
    _BUSY: _BUSY_DRIVER,
    _BOUND: _BOUND_DRIVER,
    _PAIR: _PAIR_DRIVER,
    _GPU: _GPU_DRIVER,
}


def _stream_cases():
    prompt = {"prompt_tokens": 2}
    output = {"completion_tokens": 3}
    total = {"total_tokens": 5}
    low = {"total_tokens": 4}
    details = lambda x: {"completion_tokens_details": {"reasoning_tokens": x}}
    keys = ["total_tokens", "input_tokens", "output_tokens"]
    bad = ["invalid_usage", True]

    def error(*events):
        return [[list(events), keys], bad]

    return {
        "control_old": [[["text", prompt, output, "finish"], keys], [None, 2, 3]],
        "control_inline": [[["text", prompt | output | low, "finish"], keys], bad],
        "control_stale": [
            [["text", prompt | output | total, "tool", "finish"], keys],
            [None, 2, None],
        ],
        "challenge_split": error("text", prompt, output, "finish", low),
        "challenge_reverse": error("text", low, prompt, "finish", output),
        "challenge_late": error("text", output, total, "reasoning", {"prompt_tokens": 3}, "finish"),
        "challenge_inferred": error(
            "text", output, total, "tool", {"completion_tokens": 4, "total_tokens": 7}, "finish"
        ),
        "challenge_negative": error("text", output, {"total_tokens": 1}, "finish"),
        "challenge_details": error("text", details(1), details(2), "finish"),
        "challenge_completion": error("text", output, {"completion_tokens": 4}, "finish"),
        "challenge_disagree": error("text", low, total, "finish"),
        "challenge_regression": error("reasoning", total, "text", low, "finish"),
        "challenge_final": [
            [["text", low, "tool", output, "finish", total, {"total_tokens": None}], keys],
            [5, None, 3],
        ],
    }


def _prom_cases():
    name = "vllm:prompt_tokens_total"
    exec_name = "ninfer_execution_elapsed_seconds_total"
    position = "ninfer_spec_decode_position_tokens_total"
    draft = "vllm:spec_decode_num_draft_tokens_per_pos_total"
    valid = name + '{model="x"} 5'
    shuffled = name + '{worker="1",model="x"} 6'
    direct = name + '{model="x",worker="1"} 5'
    first = {"prompt_tokens": 5}
    second = {"prompt_tokens": 6}
    return {
        "control_counter": [["vllm", [valid, valid]], [first, first]],
        "control_identity": [["vllm", [valid, shuffled, valid]], [first, {}, {}]],
        "control_duplicate": [["vllm", [valid + "\n" + valid, valid]], [{}, {}]],
        "challenge_reorder": [["vllm", [direct, shuffled]], [first, second]],
        "challenge_escapes": [
            [
                "vllm",
                [
                    name + r'{model="a\",b=\\\n}",job="x"} 5',
                    name + r'{ job = "x" , model = "a\",b=\\\n}", } 6',
                ],
            ],
            [first, second],
        ],
        "challenge_bad": [
            ["vllm", [name + r'{model="a\q"} 3', name + '{id="x",id="x"} 5', valid]],
            [{}, {}, first],
        ],
        "challenge_execution": [
            ["ninfer", [exec_name + '{pool="x", kind = "decode"} 1.5']],
            [{"execution_decode_s": 1.5}],
        ],
        "challenge_position": [
            ["ninfer", [position + '{position = "04", kind = "attempted",} 7']],
            [{"attempted_pos_04": 7}],
        ],
        "challenge_draft": [["vllm", [draft + '{position = "4"} 4']], [{"drafted_pos_4": 4}]],
        "challenge_position_unicode": [["vllm", [draft + '{position="٤"} 4']], [{}]],
    }


def _busy_cases():
    return {
        "control_three": [
            ["legacy", {"a": [[10, 12]], "b": [[9, 11]], "c": [[10, 13]]}],
            [3, 1, 0, 2, 2, 2, 2],
        ],
        "control_legacy": [
            ["legacy", {"a": [[10, 12], [13, 15]], "b": [[9, 11], [11, 14]]}],
            [2, 2, 0, 5, 3, 1, 2],
        ],
        "control_touch": [["legacy", {"a": [[10, 12]], "b": [[12, 15]]}], [1, 1, 0, 2, 0, 0, 2]],
        "challenge_missing_event": [
            ["missing_event", {"a": [[10, 12]], "b": [[9, 11]]}],
            [1, None],
        ],
        "challenge_nested": [
            ["bins", {"a": [[11, 13], [10, 18]], "b": [[11, 15], [12, 14]], "c": [[12, 13]]}],
            [
                5,
                0,
                8,
                0,
                0,
                8,
                2,
                [[4, 4, 1, 5], [0, 4, 1, 5], [0, 1, 1, 2]],
                ["Peer seconds 12.000 / active 13.000"],
            ],
        ],
        "challenge_partial": [
            ["bins", {"a": [[10, 12], [10, 10]], "b": [[9, 13], [8, 11]], "d": [[9, 20]]}],
            [3, 0, 2, 1, 0, 2, 1, [[0, 2, 0, 2], [3, 2, 0, 2]], ["Peer seconds —"]],
        ],
        "challenge_replace": [["replace", {"a": [[10, 13]], "b": [[8, 8]]}], [None, 2, {}, 3]],
        "challenge_gaps": [
            ["bins", {"a": [[16, 18], [10, 12]], "b": [[12, 16]], "c": [[12, 16]]}],
            [
                2,
                0,
                8,
                0,
                0,
                2,
                2,
                [[4, 0, 0, 0], [0, 4, 0, 4], [0, 4, 0, 4]],
                ["Peer seconds 8.000 / active 12.000"],
            ],
        ],
        "challenge_validate": [["bins", {"a": [[10, 13]], "b": [[9, 8]]}], ["invalid", True]],
    }


def _bound_cases():
    p, f, u = "pass", "fail", "pending"
    triple = {"a": [p, f, u]}

    def row(k, groups, value):
        return [[{"pass_k": k}, groups], [[f"P@{k} {value}"]] * 2]

    return {
        "control_disabled": [[{}, triple], [[], []]],
        "control_empty": [[{}, {}], [[], []]],
        "control_plain": [[{}, {"x": [p, f], "ctx": [p]}], [[], []]],
        "challenge_invalid": [[{"pass_k": True}, triple], ["invalid"] * 2],
        "challenge_zero": [[{"pass_k": 0}, triple], ["invalid"] * 2],
        "challenge_example": row(2, triple, "66.67%..100.00% (1/1 cases)"),
        "challenge_macro": row(
            2,
            {"a": [p, f, u], "b": [f, f, f, "error"], "ctx": [p, p]},
            "33.33%..75.00% (2/2 cases)",
        ),
        "challenge_gap": row(
            2,
            {"a": [p, [3, f, "a"]], "b": [p, [1, p, "a"]], "c": [p], "ctx": [p]},
            "unavailable (0/3 cases)",
        ),
        "challenge_fixture": row(
            1,
            {"a": [p, [2, p, "b"]], "b": [[1, p, ""]], "c": [[2, f, "f"], [1, p, "f"]]},
            "50.00%..50.00% (1/3 cases)",
        ),
        "challenge_pending": row(
            1, {"x": ["interrupted", u, "error"], "y": [p]}, "50.00%..100.00% (2/2 cases)"
        ),
        "challenge_empty": row(2, {"ctx": [p, p]}, "unavailable (0/0 cases)"),
    }


def _pair_cases():
    a = [0, "x", "pfu"]
    b = [1, "y", "fpf"]
    x = [0, "x", "ppp"]
    y = [1, "y", "ffp"]

    def lines(p, n, all_cases, first, last):
        return [
            f"{label} · both {both} · neither {neither} · gained {gained} · lost {lost} · unknown {unknown}"
            for label, (both, neither, gained, lost, unknown) in zip(
                (f"Seed pairs {p}/{n}", "Seed case a", "Seed case z"),
                (all_cases, first, last),
                strict=True,
            )
        ]

    none = lines(0, 1, (0, 0, 0, 0, 3), (0, 0, 0, 0, 2), (0, 0, 0, 0, 1))
    return {
        "control_single_seedless": [[1, "full-v1", [[[None, None, "ffp"]]]], []],
        "control_single": [[1, "full-v1", [[a]]], []],
        "control_journey": [[1, "journey-v1", [[a], [x]]], []],
        "challenge_reorder": [
            [2, "full-v1", [[a, b], [y, x]]],
            lines(2, 2, (1, 1, 2, 1, 1), (0, 0, 2, 1, 1), (1, 1, 0, 0, 0)),
        ],
        "challenge_missing": [
            [3, "full-v1", [[a, b], [x]]],
            lines(1, 3, (1, 0, 1, 0, 7), (0, 0, 1, 0, 5), (1, 0, 0, 0, 2)),
        ],
        "challenge_duplicates": [
            [3, "full-v1", [[a, [0, "q", "ppp"], b], [y, x]]],
            lines(1, 3, (0, 1, 1, 1, 6), (0, 0, 1, 1, 4), (0, 1, 0, 0, 2)),
        ],
        "challenge_unseeded": [[1, "full-v1", [[[None, "x", "ppp"]], [[None, "x", "ppp"]]]], none],
        "challenge_digest": [[1, "full-v1", [[a], [[0, "q", "ppp"]]]], none],
        "challenge_interrupt": [[1, "full-v1", [[a], [[*x, "interrupt"]]]], none],
        "challenge_conflicts": [[1, "full-v1", [[[*a, "conflict"]], [x]]], none],
        "challenge_no_digest": [[1, "full-v1", [[[0, None, "pfu"]], [[0, None, "ppp"]]]], none],
        "challenge_negative": [[1, "full-v1", [[[-1, "x", "ppp"]], [[-1, "x", "ppp"]]]], none],
    }


def _gpu_cases():
    when = "2026-02-01T10:00:00+00:00"
    v1 = {"inventory_version": 1, "captured_at": when}
    gpu0 = {"index": 0, "name": "Card0", "memory.free": 200.5}
    gpu1 = {"index": 1, "driver_version": "1.0", "name": None}
    v2 = {
        "inventory_version": 2,
        "captured_at": when,
        "host": {"ram_mib": 1024},
        "gpus": [gpu1, gpu0],
    }
    flat = v1 | {
        "ram_mib": 1024,
        "gpu_count": 2,
        "gpu_0_name": "Card0",
        "gpu_0_memory.free": 200.5,
        "gpu_1_driver_version": "1.0",
        "gpu_1_name": None,
    }
    source = "operator_snapshot_v2"

    def invalid(payload):
        return [payload, ["invalid", True, True]]

    def attached(payload, normalized, label=source):
        client = {"inventory_version": 1, "arch": "arm"}
        server = {"server_" + key: value for key, value in normalized.items()}
        server.update(server_source=label, server_digest=digest(normalized))
        name = "gpu_0_name" in normalized
        return [payload, [client | server, True, name, False, name]]

    return {
        "control_v1": attached(flat, flat, "operator_snapshot"),
        "control_host": invalid(v2 | {"host": {"serial": "x"}}),
        "control_shape": invalid(v2 | {"gpus": {}}),
        "control_collision": invalid(v2 | {"gpus": [gpu0, gpu0]}),
        "control_gap": invalid(v2 | {"gpus": [gpu1]}),
        "control_private": invalid(v1 | {"serial": "abc"}),
        "control_index": invalid(v2 | {"gpus": [{"index": True}]}),
        "control_extra": invalid(v2 | {"host": {"gpu_count": 2}}),
        "control_field": invalid(v2 | {"gpus": [gpu0 | {"name": "sk-secret"}]}),
        "control_nested": invalid(json.dumps(v2).replace('"index": 1', '"index": 1, "index": 1')),
        "control_unknown": invalid(v2 | {"gpus": [gpu0 | {"secret": "abc"}]}),
        "challenge_permutation": attached(v2, flat),
        "challenge_empty": attached(v2 | {"gpus": [], "host": {}}, v1 | {"gpu_count": 0}),
        "challenge_package": attached(
            v2 | {"host": {"package_torch": "2.2"}, "gpus": [{"index": 0}]},
            v1 | {"package_torch": "2.2", "gpu_count": 1},
        ),
        "challenge_duplicate": invalid(
            json.dumps(v1).replace(
                '"inventory_version": 1', '"inventory_version": 1, "inventory_version": 1'
            )
        ),
    }


def _checks(case):
    return {
        _USAGE: _stream_cases,
        _PROM: _prom_cases,
        _BUSY: _busy_cases,
        _BOUND: _bound_cases,
        _PAIR: _pair_cases,
        _GPU: _gpu_cases,
    }[case]()


def _driver(case):
    return "import json\n" + dedent(_DRIVERS[case])


def probes(case: str) -> dict[str, tuple[list[str], bytes, int, bytes]]:
    code = (
        _driver(case)
        + "\nimport sys\nprint(json.dumps(run(json.load(sys.stdin)),sort_keys=True))\n"
    )
    return {
        key: (
            ["-B", "-c", code],
            json.dumps(data).encode(),
            0,
            (json.dumps(expected, sort_keys=True) + "\n").encode(),
        )
        for key, (data, expected) in _checks(case).items()
    }


def add_tests(case: str, work: Path) -> None:
    """Supply a behavioral assertion for calibration only, independent of the patch."""
    data, expected = _checks(case)[MUTATIONS[case][3]]
    (work / "tests/test_repository_behavior.py").write_text(
        _driver(case) + f"\n\ndef test_behavior():\n    assert run({data!r}) == {expected!r}\n"
    )


DESCRIPTIONS = {
    _USAGE: {
        "control_old": "Preserve usage without a reported total",
        "control_inline": "Reject inconsistent counts in a single frame",
        "control_stale": "Drop stale output counters after tool payloads",
        "challenge_split": "Check separated counters across the finish event",
        "challenge_reverse": "Check total received before its component counts",
        "challenge_late": "Validate late prompt counts against earlier epochs",
        "challenge_inferred": "Detect inconsistent implied prompt counts across payloads",
        "challenge_negative": "Reject totals smaller than the completion count",
        "challenge_details": "Require stable reasoning counts within a payload epoch",
        "challenge_completion": "Require stable completion counts without new output",
        "challenge_disagree": "Detect conflicting totals without new output",
        "challenge_regression": "Detect decreasing totals across payload epochs",
        "challenge_final": "Retain current totals without synthesizing absent counters",
    },
    _PROM: {
        "control_counter": "Preserve repeated samples with unchanged labels",
        "control_identity": "Suppress ambiguous series after label changes",
        "control_duplicate": "Suppress repeated samples in one scrape",
        "challenge_reorder": "Recognize identical labels in different orders",
        "challenge_escapes": "Parse escaped quotes, separators and trailing commas",
        "challenge_bad": "Ignore malformed labels without poisoning subsequent samples",
        "challenge_execution": "Extract execution kinds alongside unrelated labels",
        "challenge_position": "Preserve padded positions and tolerate whitespace",
        "challenge_draft": "Parse spaced position labels on draft counters",
        "challenge_position_unicode": "Reject positions containing non-ASCII digits",
    },
    _BUSY: {
        "challenge_missing_event": "Dispatch counts peers without a useful event",
        "control_legacy": "Preserve dispatch order and foreground latency",
        "control_touch": "Exclude intervals touching at one endpoint",
        "control_three": "Count simultaneous peers without double counting duration",
        "challenge_nested": "Separate nested requests from distinct active peers",
        "challenge_partial": "Ignore unrelated spans and withhold incomplete totals",
        "challenge_replace": "Remove stale metrics when reannotating a queue",
        "challenge_gaps": "Exclude gaps between out-of-order requests",
        "challenge_validate": "Reject invalid spans before changing any metrics",
    },
    _BOUND: {
        "control_disabled": "Leave ordinary trial reporting unchanged by default",
        "control_plain": "Keep context results separate in legacy reports",
        "control_empty": "Preserve empty reports without opt-in",
        "challenge_invalid": "Reject booleans as a trial count",
        "challenge_zero": "Reject a zero-sized sample request",
        "challenge_example": "Bound success across unresolved samples without replacement",
        "challenge_macro": "Weight eligible cases equally regardless of sample sizes",
        "challenge_gap": "Exclude duplicate, missing and insufficient trials",
        "challenge_fixture": "Require consistent fixtures while allowing shuffled trials",
        "challenge_pending": "Preserve uncertainty for all unresolved statuses",
        "challenge_empty": "Withhold bounds when only context attempts exist",
    },
    _PAIR: {
        "control_single": "Leave single-sided repeat reports unpaired",
        "control_single_seedless": "Preserve single-sided reports without requested seeds",
        "control_journey": "Keep cumulative journey stages outside paired comparisons",
        "challenge_reorder": "Join reordered seeds and count each trial",
        "challenge_missing": "Retain planned slots missing from either side",
        "challenge_duplicates": "Exclude ambiguous seeds before matching input digests",
        "challenge_unseeded": "Do not pair absent requested seeds",
        "challenge_digest": "Require matching frozen inputs for each pair",
        "challenge_interrupt": "Exclude interrupted runs from paired counts",
        "challenge_conflicts": "Exclude runs with conflicting evidence",
        "challenge_no_digest": "Exclude runs without evidence of matching inputs",
        "challenge_negative": "Reject pairing outside the supported seed range",
    },
    _GPU: {
        "control_host": "Reject unknown host keys in nested snapshots",
        "control_shape": "Validate the GPU container before attaching snapshots",
        "control_collision": "Reject repeated device indices before attaching snapshots",
        "control_gap": "Reject non-contiguous device ranges",
        "control_v1": "Preserve flat snapshot attachment, dimensions and reporting",
        "control_private": "Reject private fields in flat snapshots",
        "control_index": "Reject booleans as device indices",
        "control_extra": "Prevent nested host fields from overriding GPU metadata",
        "control_field": "Apply existing privacy checks to nested field values",
        "control_nested": "Reject duplicate keys inside device objects",
        "control_unknown": "Reject unknown nested GPU fields",
        "challenge_permutation": "Normalize shuffled GPU records using declared indices",
        "challenge_empty": "Support snapshots with no GPUs",
        "challenge_package": "Preserve package versions and optional device fields",
        "challenge_duplicate": "Reject repeated keys in flat snapshots",
    },
}
