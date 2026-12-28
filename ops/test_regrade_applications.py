import hashlib
from types import SimpleNamespace

import pytest
import regrade_applications as review

from maxbrrr import app_cases, application


def test_only_named_probes_change():
    for case in application.CASES:
        old, new = app_cases.probes(case), review.probes(case)
        assert list(old) == list(new)
        assert {k for k in old if old[k] != new[k]} == review.CHANGED.get(case, set())


async def test_recheck_preserves_submission_and_rejects_drift(tmp_path, monkeypatch):
    case = app_cases.ILLUSTRATION
    attempt = application.plan(case)
    attempt.status, attempt.error = "fail", "requirements"
    attempt.checks = {
        "complete_reply": False,
        "raw_html": False,
        "edit_scope": True,
        "challenge_layering": False,
        "console_clean": True,
    }
    run = SimpleNamespace(id="example", protocol="application-single-v1")
    path = tmp_path / ".local/tasks" / run.id / attempt.key / "application.txt"
    path.parent.mkdir(parents=True)
    assert (await review.review(tmp_path, run, attempt))["reviewed"] is None
    path.write_bytes(b"partial")
    with pytest.raises(ValueError, match="Source mismatch"):
        await review.review(tmp_path, run, attempt)
    attempt.outcomes["source_hash"] = hashlib.sha256(path.read_bytes()).hexdigest()

    async def simulate(html, probes):
        assert html == b"partial"
        return {"challenge_layering": probes == review.probes(case), "console_clean": True}

    monkeypatch.setattr(review, "render", simulate)
    result = await review.review(tmp_path, run, attempt)
    assert result["changed_checks"] == {"challenge_layering": True}
    assert result["reviewed"] == "fail"
    assert not attempt.checks["challenge_layering"]
    attempt.checks["console_clean"] = False
    assert (await review.review(tmp_path, run, attempt))["evidence"] == "unstable"


browser = pytest.mark.skipif(
    not application.ready(), reason="requires pinned optional Lima Chromium"
)


@browser
@pytest.mark.parametrize("case", application.CASES)
async def test_review_calibration(case):
    for submit in (app_cases.reference, app_cases.partial):
        checks = await review.render(submit(case).encode(), review.probes(case))
        if submit is app_cases.reference:
            assert all(checks.values())
        else:
            assert not checks[app_cases.MUTATIONS[case][2]]


@browser
async def test_visible_labeled_counts():
    case = app_cases.LEDGER
    page = app_cases.reference(case).replace(
        "el(k).textContent=v;", "el(k).textContent=k==='accepted'?v+' Accepted':k+': '+v;"
    )
    old = await review.render(page.encode(), app_cases.probes(case))
    assert not old["challenge_initial"]
    assert all((await review.render(page.encode(), review.probes(case))).values())
    for bad in ("(v+1)+' Accepted'", "v+' Accepted 1'", "v+' Rejected'"):
        wrong = page.replace("v+' Accepted'", bad)
        assert not (await review.render(wrong.encode(), review.probes(case)))["challenge_initial"]


@browser
async def test_spokes_and_hidden_wheels():
    case = app_cases.ILLUSTRATION
    page = app_cases.reference(case)
    spokes = '<path d="M176 275V335M442 275V335" stroke="#edf" stroke-width="4"/>'
    decorated = page.replace("</svg>", spokes + "</svg>")
    assert not (await review.render(decorated.encode(), app_cases.probes(case)))[
        "challenge_layering"
    ]
    assert all((await review.render(decorated.encode(), review.probes(case))).values())
    body = next(line for line in page.splitlines() if 'id="body"' in line)
    behind = page.replace(body, "").replace("</svg>", body + "</svg>")
    assert not (await review.render(behind.encode(), review.probes(case)))["challenge_layering"]
