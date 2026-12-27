"""Static checks only. The Linux calibration suite executes submissions in isolation."""

import ast
import json
from pathlib import Path

import pytest

from spark_eval import repo_hard_python as jobs
from spark_eval import repo_python, repository


@pytest.mark.parametrize("case", jobs.CASES)
def test_pinned_issue_and_partial_solution(case, tmp_path):
    root = tmp_path / "source"
    original = repository.spark_files()
    for path, data in original.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    jobs.prepare(case, root)
    assert case not in repo_python.CASES
    assert repository.tree(root) == original
    jobs.solve(case, root)
    modified = {key: data for key, data in repository.tree(root).items() if data != original[key]}
    assert modified
    for name, source in modified.items():
        assert name.startswith("src/spark_eval/") and jobs.allowed(case, name)
        ast.parse(source)
    path, old, partial, check = jobs.MUTATIONS[case]
    solution = modified[path].decode()
    assert old != partial and old in solution
    assert check in jobs.probes(case) and check.startswith("challenge_")
    ast.parse(solution.replace(old, partial, 1))
    jobs.add_tests(case, root)
    extra = repository.tree(root).keys() - original.keys()
    assert len(extra) == 1
    name = next(iter(extra))
    assert jobs.allowed(case, name) and Path(name).parent == Path("tests")
    parsed = ast.parse((root / name).read_bytes())
    assert any(isinstance(node, ast.Assert) for node in ast.walk(parsed))
    assert not jobs.allowed(case, "tests/nested/test_signal.py")
    assert not jobs.allowed(case, "tests/conftest.py")
    assert not jobs.allowed(case, "src/spark_eval/__init__.py")


@pytest.mark.parametrize("case", jobs.CASES)
def test_deterministic_probes_and_explanations(case):
    checks = jobs.probes(case)
    assert checks == jobs.probes(case)
    assert sum(key.startswith("control_") for key in checks) >= 3
    assert sum(key.startswith("challenge_") for key in checks) >= 4
    assert jobs.DESCRIPTIONS[case].keys() == checks.keys()
    assert len(set(jobs.DESCRIPTIONS[case].values())) == len(checks)
    for name, (args, stdin, code, stdout) in checks.items():
        assert len(args) == 3 and args[:2] == ["-B", "-c"]
        ast.parse(args[-1])
        assert json.loads(stdin) is not None
        assert code == 0 and json.loads(stdout) is not None
        assert jobs.DESCRIPTIONS[case][name].isprintable()
