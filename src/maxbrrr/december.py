"""Frozen December vLLM coding-probe.py and coding_repairs.py literals."""

TASKS = {
    "merge": (
        """merge(xs) merges closed integer intervals only when they overlap or share an endpoint in arbitrary order into sorted tuples. Do not mutate input.""",
        r"""x=[(7,8),(3,6),(1,3),(2,2)]
assert merge(x)==[(1,6),(7,8)] and x[0]==(7,8)
assert merge([])==[] and merge([(4,4),(-2,4)])==[(-2,4)]""",
    ),
    "window": (
        """window(s,t) returns the shortest substring of s containing all characters of t including multiplicities. Earliest tie. Empty string if impossible or t empty. Linear time.""",
        r"""assert window('ADOBECODEBANC','ABC')=='BANC'
assert window('aabca','aa')=='aa' and window('abc','aa')==''
assert window('abc','')=='' and window('abxba','ab')=='ab'
assert window('🍏ab🍏','🍏🍏')=='🍏ab🍏'""",
    ),
    "deps": (
        """order(deps) takes a dict mapping string tasks to lists of prerequisites. Include implicit nodes. Return lexicographically smallest valid topological order, or None for cycles. Ignore duplicate edges.""",
        r"""assert order({'z':['a','a'],'a':['x'],'y':[]})==['x','a','y','z']
assert order({'x':['y'],'y':['x']}) is None and order({})==[]
assert order({'a':['a']}) is None""",
    ),
    "cache": (
        """Implement class LRU(capacity) with get(key) returning -1 on miss and put(key,value) updating recency, evict least recently used. Support capacity zero and average O(1).""",
        r"""c=LRU(2)
c.put(1,1);c.put(2,2);assert c.get(1)==1
c.put(3,3);assert c.get(2)==-1
c.put(1,4);c.put(4,4);assert c.get(3)==-1 and c.get(1)==4
c=LRU(0);c.put(1,1);assert c.get(1)==-1""",
    ),
}
REPAIRS = {
    "pages": (
        """Fix collect(fetch). fetch(cursor) returns (list_of_items, next_cursor). Start with None and stop only when the returned cursor is None. Empty pages are valid. Raise ValueError on a repeated non-None cursor before fetching it twice. Preserve order and duplicates.
def collect(fetch):
    result = []
    cursor = None
    while True:
        items, cursor = fetch(cursor)
        result.extend(items)
        if not items or not cursor:
            return result""",
        r"""
pages = {None: ([1],0), 0: ([],''), '': ([1,2],None)}
assert collect(pages.__getitem__) == [1,1,2]
assert collect(lambda _: ([],None)) == []
calls = []
def fetch(c):
    calls.append(c)
    assert len(calls) <= 3
    return [], {None:0,0:1,1:0}[c]
try: collect(fetch)
except ValueError: pass
else: assert False
assert calls == [None,0,1]""",
    ),
    "chunks": (
        """Fix lines(chunks), a lazy generator consuming arbitrary bytes chunks of valid UTF-8. Split on LF, removing a CR only immediately before LF. Preserve empty lines, split codepoints and a final nonempty unterminated line. Don't buffer the whole stream.
def lines(chunks):
    for chunk in chunks:
        yield from chunk.decode().splitlines()""",
        r"""
data = 'x\r\n🍎\n\nend\r'.encode()
assert list(lines(bytes([i]) for i in data)) == ['x','🍎','','end\r']
assert list(lines([b'',b'abc\r',b'\r\n'])) == ['abc\r']
assert list(lines([])) == []
def source():
    yield b'a\nb'
    raise ValueError
assert next(iter(lines(source())))=='a'""",
    ),
    "settings": (
        """Fix overlay(base, patch) on nested dictionaries of JSON data. Merge dicts recursively. None in a patch dict deletes that key, even within a newly inserted dict. Lists replace as a unit and None inside a list stays. Return a result sharing no mutable objects with inputs. Do not mutate inputs.
def overlay(base, patch):
    out = base.copy()
    for k,v in patch.items():
        if isinstance(v,dict):
            out[k] = overlay(out.get(k,{}), v)
        else:
            out[k] = v
    return out""",
        r"""
a={'x':[1],'y':{'foo':1,'bar':2},'z':5}
b={'y':{'foo':None},'z':{'a':None,'b':[None,{}]},'n':None}
r=overlay(a,b)
assert r=={'x':[1],'y':{'bar':2},'z':{'b':[None,{}]}}
r['x'].append(2)
r['z']['b'][1]['foo']=1
assert a=={'x':[1],'y':{'foo':1,'bar':2},'z':5}
assert b=={'y':{'foo':None},'z':{'a':None,'b':[None,{}]},'n':None}""",
    ),
    "paths": (
        """Fix select(paths, root). These are absolute POSIX paths, no filesystem access. Normalize dot, dot-dot and repeated slashes (including leading ones). Return normalized paths strictly below the normalized root in input order without duplicates. Linear in total input size.
def select(paths, root):
    return [p for p in paths if p.startswith(root)]""",
        r"""
assert select(['/a/b/../c','/a/b','/a/bb','/a/b/c','/a//b/./c','//a/b/z'],'/a/x/../b/')==['/a/b/c','/a/b/z']
assert select(iter(['/','/x/..','/aa','//aa/b','/aa']),'//')==['/aa','/aa/b']""",
    ),
}
