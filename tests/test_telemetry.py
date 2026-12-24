import httpx
import pytest

from spark_eval import telemetry as t
from spark_eval.config import Profile
from spark_eval.domain import Run


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(t.sensors, "sample", dict)
    monkeypatch.setattr(t.sensors, "pacing", lambda *args: {})
    monkeypatch.setattr(t, "PROC", tmp_path)
    monkeypatch.setattr(t, "CGROUP", tmp_path)
    return Run(
        profile="test",
        engine="vllm",
        model="demo",
        protocol="speed-v1",
        evaluator="test",
        settings={},
        attempts=[],
    )


def profile(engine="vllm"):
    return Profile.model_construct(engine=engine, url="https://synthetic.invalid/v1", model="demo")


def replies(*values, path="/metrics"):
    responses = iter(values)

    def serve(request):
        assert request.method == "GET" and request.url.path == path
        value = next(responses)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, dict):
            return httpx.Response(200, json=value)
        if isinstance(value, int):
            return httpx.Response(value)
        return httpx.Response(200, text=value)

    return httpx.AsyncClient(transport=httpx.MockTransport(serve))


async def test_vllm_window_and_log(run, tmp_path):
    def metrics(shift):
        return f"""
process_start_time_seconds 1693371100.0
vllm:spec_decode_num_drafts_total{{model_name="private"}} {5 + shift * 2}
vllm:spec_decode_num_draft_tokens_total {30 + shift * 6}
vllm:spec_decode_num_accepted_tokens_total {15 + shift * 3}
vllm:spec_decode_num_draft_tokens_per_pos_total{{engine="0",position="1"}} {8 + shift}
vllm:spec_decode_num_accepted_tokens_per_pos_total{{engine="0",position="1"}} {8 + shift}
vllm:spec_decode_num_verified_tokens_per_pos_total{{position="1",engine="0"}} {8 + shift * 2}
vllm:request_prefill_time_seconds_sum 1.{shift}
vllm:request_decode_time_seconds_sum 2.{shift}
vllm:kv_cache_usage_perc 0.{4 - shift}
vllm:prefix_cache_queries_total 5
vllm:num_preemptions_total {shift}
vllm:num_requests_waiting NaN
vllm:private 1337
"""

    assert not t.summary(run)
    log = tmp_path / "private"
    log.write_text("SpecDecoding metrics: Accepted: 100 tokens\n")
    async with replies(metrics(0), metrics(1)) as http, t.monitor(run, http, profile(), log=log):
        with log.open("a") as f:
            f.write("private\n")
            f.write(
                "Engine 000: Avg prompt throughput: 21.3 tokens/s, Waiting: 1 reqs, "
                "GPU KV cache usage: 3.1%, Prefix cache hit rate: 53.4%\n"
            )
            f.write(
                "SpecDecoding metrics: Mean acceptance length: 1.86, Accepted: 494 tokens, "
                "Drafted: 576 tokens, Verified: 576 tokens, Per-position acceptance rate: "
                "0.858, 0.202, Avg Draft acceptance rate: 85.8%\n"
            )
    data = run.machine
    assert data["engine_accepted_per_drafted"] == 0.5
    assert data["engine_mean_acceptance_length"] == 2.5
    assert data["engine_per_draft_pos_1"] == 1
    assert data["engine_per_round_pos_1"] == 0.5
    assert data["engine_verified_pos_1"] == 2
    assert data["engine_request_prefill_s"] == pytest.approx(0.1)
    assert data["engine_request_decode_s"] == pytest.approx(0.1)
    assert data["engine_kv_usage_max"] == 0.4
    assert data["engine_preemptions"] == 1
    assert "engine_prefix_hit_rate" not in data and "engine_waiting_max" not in data
    assert data["log_per_draft_pos_1_last"] == 0.202
    assert data["log_accepted"] == 494 and data["log_prefix_hit_pct_last"] == 53.4
    assert "private" not in run.model_dump_json()
    assert "mean acceptance length 2.5" in t.summary(run)


async def test_ninfer_distinct_proposed_verified_attempted(run):
    def metrics(n):
        return f"""
ninfer_spec_decode_rounds_total {3 * n}
ninfer_spec_decode_proposed_tokens_total {12 * n}
ninfer_spec_decode_draft_tokens_total {9 * n}
ninfer_spec_decode_accepted_tokens_total {6 * n}
ninfer_spec_decode_committed_draft_tokens_total {5 * n}
ninfer_spec_decode_position_tokens_total{{position="1",kind="attempted"}} {3 * n}
ninfer_spec_decode_position_tokens_total{{position="1",kind="accepted"}} {2 * n}
ninfer_decode_tokens_total {10 * n}
ninfer_decode_row_rounds_total {5 * n}
"""

    async with replies(metrics(1), metrics(2)) as http, t.monitor(run, http, profile("ninfer")):
        pass
    data = run.machine
    assert data["engine_accepted_per_proposed"] == 0.5
    assert data["engine_accepted_per_verified"] == 2 / 3
    assert data["engine_committed_drafts"] == 5
    assert data["engine_per_attempt_pos_1"] == 2 / 3
    assert data["engine_decode_tokens_per_row_round"] == 2
    assert "engine_mean_acceptance_length" not in data


async def test_hibana_batch_rounds_and_cache(run):
    def sample(n):
        return {
            "config": {"private": "private"},
            "scheduler": {
                "prefill_tokens": 5 * n,
                "queued": 3 - n,
                "cache": {"hits": n, "cached_tokens": 20 * n},
            },
            "spec_stats": {"accepted": 6 * n, "proposed": 8 * n, "rounds": 2 * n, "emitted": 7 * n},
        }

    async with (
        replies(sample(1), sample(2), path="/get_server_info") as http,
        t.monitor(run, http, profile("hibana")),
    ):
        pass
    data = run.machine
    assert data["engine_accepted_per_proposed"] == 0.75
    assert data["engine_emitted_per_batch_round"] == 3.5
    assert data["engine_cache_hits"] == 1 and data["engine_queued_max"] == 2
    assert "private" not in run.model_dump_json()


async def test_sglang_log_only(run, tmp_path):
    log = tmp_path / "server.log"
    log.touch()
    async with replies(404, 404) as http, t.monitor(run, http, profile("sglang"), log=log):
        log.write_text(
            "Prefill batch, #new-seq: 1, #new-token: 108, #cached-token: 17, full token usage: 0.02, "
            "#queue-req: 2, input throughput (token/s): 6.91\n"
            "Decode batch, #running-req: 1, accept len: 7.62, accept rate: 0.44, "
            "cuda graph: True, gen throughput (token/s): 79.85, #queue-req: 0\n"
        )
    data = run.machine
    assert data["engine_status"] == "unavailable"
    assert data["log_cached_tokens"] == 17 and data["log_queued_max"] == 2
    assert data["log_accept_rate_last"] == 0.44 and data["log_accept_length_last"] == 7.62
    assert data["log_generation_tps_last"] == 79.85
    assert "log_accepted" not in data and "log_rounds" not in data


@pytest.mark.parametrize(
    ("after", "flag"),
    [
        ("process_start_time_seconds 2\nvllm:prompt_tokens_total 50", "engine_restarted"),
        ("vllm:prompt_tokens_total 1", "engine_counter_reset"),
        (httpx.ConnectError("private"), "engine_unreachable"),
    ],
)
async def test_lost_server_keeps_original_exception(run, tmp_path, after, flag):
    before = "process_start_time_seconds 1\nvllm:prompt_tokens_total 25"
    log = tmp_path / "engine"
    log.write_text("private")
    with pytest.raises(RuntimeError, match="interrupted"):
        async with replies(before, after) as http, t.monitor(run, http, profile(), log=log):
            log.rename(tmp_path / "old")
            log.touch()
            raise RuntimeError("interrupted")
    assert run.machine[flag]
    assert run.machine["log_status"] == "rotated"
    assert "engine_prompt_tokens" not in run.machine
    assert "private" not in run.model_dump_json()


async def test_local_pressure_and_service(run, tmp_path, monkeypatch):
    (tmp_path / "pressure").mkdir()
    group = tmp_path / "private"
    group.mkdir()

    def systemctl(args, **kwargs):
        assert args[:3] == ["systemctl", "--user", "show"]
        assert args[-2:] == ["--", "private.service"]
        return "InvocationID=private\nActiveState=active\nControlGroup=/private\nResult=success\n"

    monkeypatch.setattr(t.subprocess, "check_output", systemctl)

    def sample(n):
        (tmp_path / "meminfo").write_text(
            f"MemAvailable: {100 - n} kB\nSwapTotal: 50 kB\nSwapFree: {50 - n} kB\n"
        )
        (tmp_path / "vmstat").write_text(f"pgmajfault {n}\npswpin {n}\npswpout {n}\n")
        (tmp_path / "pressure/memory").write_text(f"some avg10=1.1 total={n}\nfull avg10=0 total=0")
        (tmp_path / "diskstats").write_text(
            f"259 0 nvme0n1 1 1 {n} 1 1 1 {2 * n} 0\n259 1 nvme0n1p1 1 1 {n} 1 1 1 {2 * n} 0\n"
        )
        (group / "memory.events").write_text(f"oom {n}\noom_kill {n}\n")
        (group / "memory.current").write_text(str(1000 * n))
        (group / "memory.peak").write_text("50000")

    sample(1)
    async with (
        replies() as http,
        t.monitor(run, http, profile("generic"), service="private.service"),
    ):
        sample(2)
    data = run.machine
    assert data["host_available_kib_min"] == 98 and data["host_swap_used_kib_max"] == 2
    assert data["host_available_kib_before"] == 99 and data["host_available_kib_after"] == 98
    assert data["host_memory_psi_some_us"] == 1 and data["host_memory_psi_full_us"] == 0
    assert data["host_pgmajfault"] == data["host_pswpin"] == data["host_pswpout"] == 1
    assert data["host_disk_read_bytes"] == 512 and data["host_disk_write_bytes"] == 1024
    assert (
        data["service_sampled_bytes_max"] == 2000
        and data["service_lifetime_peak_bytes_max"] == 50000
    )
    assert data["service_oom_kill"] == 1 and not data["service_inactive"]
    assert "private" not in run.model_dump_json()


async def test_changed_series_and_multiple_pools(run):
    def scrape(name, count):
        return f"""
ninfer_prompt_tokens_total{{model_name="{name}"}} {count}
ninfer_context_kv_page_groups{{pool_id="0"}} 15
ninfer_context_kv_page_groups{{pool_id="1"}} 23
ninfer_execution_elapsed_seconds_total{{kind="decode"}} {count}.25
ninfer_execution_elapsed_seconds_total{{kind="prefill"}} {count}.5
ninfer_preemptions_total {count}
"""

    async with (
        replies(scrape("private1", 1), scrape("private2", 2)) as http,
        t.monitor(run, http, profile("ninfer")),
    ):
        pass
    assert run.machine["engine_ambiguous_series"]
    assert run.machine["engine_preemptions"] == 1
    assert run.machine["engine_execution_decode_s"] == 1
    assert run.machine["engine_execution_prefill_s"] == 1
    assert "engine_prompt_tokens" not in run.machine
    assert "engine_kv_page_groups_max" not in run.machine
    assert "private" not in run.model_dump_json()


async def test_unit_restart_blocks_counter_deltas(run, monkeypatch):
    invocations = iter(["private1", "private2"])
    monkeypatch.setattr(t, "_service", lambda unit: ({"oom": 0}, next(invocations)))
    async with (
        replies("vllm:prompt_tokens_total 0", "vllm:prompt_tokens_total 24") as http,
        t.monitor(run, http, profile(), service="private"),
    ):
        pass
    assert run.machine["service_restarted"]
    assert "engine_prompt_tokens" not in run.machine and "service_oom" not in run.machine
    assert "private" not in run.model_dump_json()


def test_periodic_minimum_and_reset_across_observation_gap():
    window = t._Window()
    window.observe({"available_kib_min": 200, "pgmajfault": 10})
    window.observe({"available_kib_min": 35, "pgmajfault": 40})
    window.observe({})
    window.observe({"available_kib_min": 100, "pgmajfault": 20})
    assert window.reset
    assert window.totals() == {"available_kib_min": 35}
    assert window.samples == 3


async def test_busy_clock_and_pacing_in_report(run, monkeypatch):
    busy = iter([2350, 600])
    monkeypatch.setattr(t.sensors, "sample", lambda: {"gpu_0_busy_sm_mhz": next(busy)})
    monkeypatch.setattr(t.sensors, "pacing", lambda *args: {"service_pacing_notices": 3})
    monkeypatch.setattr(t, "_service", lambda _: ({}, None))
    async with replies(404, 404) as http, t.monitor(run, http, profile("generic"), service="demo"):
        pass
    assert run.machine["sensor_gpu_0_busy_sm_mhz_min"] == 600
    assert run.machine["sensor_gpu_0_busy_sm_mhz_max"] == 2350
    assert "3 log notices" in t.summary(run)
