from pathlib import Path

from grader import report, run

source = {"single.py": Path("single.py").read_bytes()}
driver = """
import ast,asyncio,secrets,sys,types
tree=ast.parse(open("single.py").read())
tree.body=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))]
exec(compile(tree,"single.py","exec",flags=__import__("__future__").annotations.compiler_flag))
httpx=types.SimpleNamespace(HTTPError=OSError)
size=int(sys.argv[1])
class Client:
    async def post(self,*args,**kwargs):
        if sys.argv[2]=="offline":
            raise OSError
        return types.SimpleNamespace(raise_for_status=lambda:None,json=lambda:{"count":size-128})
prefix,flag=asyncio.run(calibrate(Client(),types.SimpleNamespace(url="local",model="test"),size))
print(prefix.count("def transform_"),flag)
"""


def check(size, mode="offline"):
    code, out = run(source, "python3", "-c", driver, str(size), mode)
    if code or len(out.split()) != 2:
        return False
    count, flag = out.split()
    if not count.isdigit() or len(count) > 6:
        return False
    if mode == "ok":
        return flag == b"tokenized_prefix"
    predicted = 64 + sum(17 + 2 * len(str(i)) for i in range(int(count)))
    return flag == b"estimated_prefix" and abs(predicted - (size - 128)) < 32


report(
    small=check(1024) and check(4096),
    large=check(262144) and check(32768),
    tokenized=check(4096, "ok"),
)
