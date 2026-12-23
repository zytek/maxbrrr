from html.parser import HTMLParser

from typer.testing import CliRunner

from spark_eval import history, viewer
from spark_eval.cli import app
from spark_eval.domain import Attempt, Run


def sample():
    return Run(
        profile="reference",
        model="model",
        engine="generic",
        evaluator="test",
        protocol="single-coding-v1",
        settings={"timing": "sse-read-v1", "grader": "python-v2"},
        attempts=[
            Attempt(
                case=name,
                status="pass",
                finish="stop",
                metrics={
                    "input_tokens": 100,
                    "output_tokens": 30,
                    "elapsed_s": 0.5,
                    "ttft_s": 0.01,
                    "e2e_tps": 60,
                },
            )
            for name in ("ok", "lost", "warmed")
        ],
    )


class Offline(HTMLParser):
    def handle_starttag(self, tag, attrs):
        assert tag not in ("script", "img", "link", "iframe", "object", "form")
        for key, value in attrs:
            assert not key.startswith("on") and key != "src"
            if key == "href":
                assert value.startswith("#")


def test_offline_comparison(tmp_path):
    a = sample()
    b = sample()
    b.profile = "candidate"
    b.settings.update(effort="high", purpose="validation")
    b.attempts[1].status = "fail"
    b.attempts[2].flags.append("unexpected_reuse")
    for run in (a, b):
        history.finish(tmp_path, run)
    (tmp_path / "reports" / f"{a.id}.md").write_text("PRIVATE")
    runner = CliRunner()
    args = ["--root", str(tmp_path), "html", a.id, b.id]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    path = tmp_path / "reports" / f"{a.id}-vs-{b.id}.html"
    page = path.read_text()
    assert "PRIVATE" not in page and "Validation only" in page
    assert "3 matched · 1 comparable successes" in page
    assert "Lost 1" in page and "new failure" in page and "workload_changed" in page
    assert 'id="e2e_tps"' in page and page.count('class="row"') == 4
    assert runner.invoke(app, args).exit_code != 0 and path.read_text() == page
    assert runner.invoke(app, args + ["--output", str(tmp_path / "data.json")]).exit_code != 0
    assert runner.invoke(app, ["--root", str(tmp_path), "html", "../bad"]).exit_code != 0


def test_untrusted_markup_and_missing_evidence():
    x, y = sample(), sample()
    y.evidence["opaque"] = "</article><script>alert(1)</script> ![x](https://example.test/)"
    y.settings["grader"] = "other"
    y.attempts[1].metrics.clear()
    page = viewer.render(x, y)
    assert "No comparable chart data" in page and "0 matched" in page
    assert "default-src 'none'" in page and "&lt;script&gt;" in page
    parser = Offline()
    parser.feed(page)
    parser.close()
    assert "Available for 2 of 3" in viewer.render(y)


def test_timeline_and_failed_background():
    a, b = sample(), sample()
    for r in (a, b):
        r.protocol = "parallel-speed-v1"
        r.duration_s = 1
        r.settings["concurrency"] = 2
        r.evidence["client_peak"] = 2
        for row in r.attempts:
            row.metrics.update(requests=1, dispatch_0_s=0.1, complete_0_s=0.6)
    b.attempts[0].status = "fail"
    page = viewer.render(a, b)
    assert "invalid_queue" in page and "No comparable chart data" in page
    assert "Concurrent requests" in page and "left:10.0000%;width:50.0000%" in page


def test_large_report_retains_data_without_table_tree(monkeypatch):
    x = sample()
    x.evidence["last_field"] = "<script>invalid()</script>"
    monkeypatch.setattr(viewer, "_TABLE_LIMIT", 100)
    page = viewer.render(x)
    assert "<pre>" in page and "&lt;script&gt;" in page and "<table>" not in page
    assert "last_field" in page and "warmed.1" in page
