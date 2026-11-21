#!/usr/bin/env python3
"""Host checks for runtime_opt overlay (supervisor policy, shm fallback, mlock degrade)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import phoenix_mlock as mlock
import phoenix_model_router as router
import phoenix_process_guard as pguard
import phoenix_runtime_amp as amp
import phoenix_runtime_opt as ropt
import phoenix_shm_channel as shm
import phoenix_speculative_bridge as spec
import phoenix_supervisor as s


def test_supervisor_rss_and_health() -> None:
    specs = [
        {"role": "gateway", "cmd_env": "PHOENIX_GATEWAY_CMD"},
        {"role": "frontend", "cmd_env": "PHOENIX_FRONTEND_CMD"},
        {"role": "llama", "cmd_env": "PHOENIX_LLAMA_CMD", "restartIfDead": False},
        {"role": "llama-draft", "cmd_env": "PHOENIX_LLAMA_DRAFT_CMD", "secondLlamaServer": True},
    ]
    observed = [
        {"role": "gateway", "alive": False},
        {"role": "frontend", "alive": False},
        {"role": "llama", "alive": True, "overMem": True},
        {"role": "llama-draft", "alive": False},
    ]
    decisions = s.plan_and_act(observed, specs, Path("."), dry_run=True)
    by = {d["role"]: d for d in decisions}
    assert by["gateway"]["action"] == "start"
    assert by["frontend"]["action"] == "start"
    assert by["llama"]["action"] == "leave"
    assert by["llama-draft"]["reason"] == "parallel_1_forbids_second_slot_server"
    assert s.refuse_llama_health("llama", "http://127.0.0.1:8082/health")
    assert not s.refuse_llama_health("gateway", "http://127.0.0.1:5080/api/health")

    fuse = [
        {"role": "frontend", "alive": True, "overMem": True, "pid": 9},
        {"role": "llama", "alive": True, "overMem": True, "pid": 22},
    ]
    fuse_specs = [
        {"role": "frontend", "cmd_env": "PHOENIX_FRONTEND_CMD"},
        {"role": "llama", "cmd_env": "PHOENIX_LLAMA_CMD", "restartIfDead": False},
    ]
    fuse_d = {d["role"]: d for d in s.plan_and_act(fuse, fuse_specs, Path("."), dry_run=True)}
    assert fuse_d["frontend"]["action"] == "leave"
    assert fuse_d["llama"]["action"] == "leave"


def test_process_guard_llama_not_in_kill_group() -> None:
    overlay = ropt.load_overlay(
        {
            "runtime_opt": {
                "enabled": True,
                "profile": "linux_rdk",
                "process_guard": {"enabled": True},
            }
        }
    )
    llama = pguard.plan_guard("llama", overlay)
    gw = pguard.plan_guard("gateway", overlay)
    assert llama["mayCleanupTree"] is False
    assert llama["useJobObject"] is False
    assert llama["useCgroupV2"] is False
    assert llama["oomScoreAdj"] < 0
    assert gw["mayCleanupTree"] is True
    assert gw["oomScoreAdj"] > 0
    assert llama["oomScoreAdj"] < gw["oomScoreAdj"]
    fake = pguard.attach_child("gateway", 0, overlay)
    assert fake["degraded"] is True
    assert fake.get("cgroupStatus") in ("skipped", "degraded_oom_only", "skipped_llama") or fake["applied"] is False


def test_speculative_no_second_server() -> None:
    overlay = {
        "parallel": 1,
        "speculative": {
            "enabled": True,
            "draftModel": "GGUF_models/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf",
            "forbidSecondServerWhenParallel1": True,
            "neverRestartLiveLlama": True,
        },
    }
    refused = spec.plan_speculative(overlay, want_standalone_draft_server=True)
    assert refused["refuse"] is True
    assert refused["spawnSecondServer"] is False
    assert refused["reason"] == "parallel_1_forbids_second_slot_server"
    live = spec.plan_speculative(overlay, llama_already_running=True)
    assert live["sameProcessArgs"] == []
    assert live["reason"] == "llama_alive_leave_no_reflag"
    cold = spec.plan_speculative(overlay, llama_already_running=False)
    assert "--model-draft" in cold["sameProcessArgs"]
    assert cold["spawnSecondServer"] is False
    req = spec.request_speculative({"draftMax": 99, "draftMin": 80, "draftPMin": 2.0})
    assert req["speculative.n_max"] == 16
    assert req["speculative.n_min"] == 16
    assert req["speculative.p_min"] == 0.95


def test_router_never_dual() -> None:
    overlay = {
        "flags": {"model_router": True},
        "model_router": {
            "longTaskChars": 4000,
            "organs": {"caption": "tinyllama", "mission": "llama", "chat": "auto"},
        },
    }
    cap = router.route_task(80, "caption", overlay, llama_up=True, tiny_up=True)
    long = router.route_task(9000, "chat", overlay, llama_up=True, tiny_up=True)
    assert cap["backend"] == "tinyllama"
    assert long["backend"] == "llama"
    assert cap["dualSlot"] is False and long["dualSlot"] is False


def test_shm_fallback() -> None:
    ch = shm.ShmChannel()
    with tempfile.TemporaryDirectory() as td:
        ok = ch.open("phoenix_opt_test", 4096, Path(td), force_fallback=True)
        assert ok
        assert ch.backend == "file"
        assert ch.write(shm.heartbeat_payload([{"role": "llama", "alive": True}]))
        back = json.loads(ch.read())
        assert back["llamaHealth"] == "do_not_curl_/health"
        ch.close()


def test_mlock_degrade() -> None:
    buf = bytearray(4096)
    got = mlock.try_lock(buf, {"mlock": {"maxBytes": 1024, "degradeOnFail": True}})
    assert got["locked"] is False
    assert got["degraded"] is True
    assert got["reason"] == "over_max_bytes"
    small = bytearray(4096)
    again = mlock.try_lock(small, {"mlock": {"maxBytes": 8192, "degradeOnFail": True}})
    assert again["degraded"] or again["locked"]
    assert "reason" in again
    huge = ropt.clamp_mlock_bytes(2 * 1024 * 1024 * 1024)
    assert huge == ropt.MLOCK_HARD_CAP_BYTES
    assert huge <= 64 * 1024 * 1024
    assert mlock.llama_mlock_args({"flags": {"mlock": True}, "mlock": {"llamaServerFlag": True}}) == []


def test_real_phoenix_json_keys() -> None:
    root = json.loads(
        (Path(__file__).resolve().parents[1] / "config" / "phoenix.json").read_text(
            encoding="utf-8"
        )
    )
    overlay = ropt.load_overlay(root)
    assert overlay["raw"].get("speculative", {}).get("enabled") is False
    assert overlay["watchdog"]["neverCurlLlamaHealth"] is True
    assert overlay["watchdog"]["neverLanProbeLlama"] is True
    assert overlay["watchdog"]["rssFuseGatewayOnly"] is True
    assert overlay["speculative"]["forbidSecondServerWhenParallel1"] is True
    assert overlay["flags"]["will_gate"] is True
    assert overlay["raw"].get("valence_bias", {}).get("enabled") is False
    assert overlay["raw"].get("hivemind", {}).get("neverDualSlot") is True
    assert (overlay.get("survivability") or {}).get("neverTouchLlama", True) is True
    assert overlay["mlock"]["llamaServerFlag"] is False
    assert overlay["mlock"]["maxBytes"] <= ropt.MLOCK_HARD_CAP_BYTES
    assert overlay["mlock"]["hardCapBytes"] == ropt.MLOCK_HARD_CAP_BYTES
    assert overlay["process_guard"]["cgroupDegradeToOom"] is True
    assert overlay["process_guard"]["oom"]["llama"] < 0
    assert overlay["process_guard"]["oom"]["gateway"] > 0
    note = overlay["boardCapNote"]
    assert "64MiB" in note or "64" in note
    assert "885" in note
    assert s.llama_probe_host("192.168.0.107") == "127.0.0.1"
    assert s.llama_probe_host("127.0.0.1") == "127.0.0.1"
    llama_svc = s.default_services(s.supervisor_cfg(Path(__file__).resolve().parents[1] / "config" / "phoenix.json"))
    llama = next(x for x in llama_svc if x["role"] == "llama")
    assert llama["host"] == "127.0.0.1"


def test_amplifiers() -> None:
    overlay = {"flags": {"survivability": True}, "survivability": {"diskFreeLowPct": 10, "swapHighPct": 70, "swapCriticalPct": 85, "maxInFlightFloor": 1}}
    tight = amp.plan_survive({"diskFreePct": 5, "swapUsedPct": 10}, overlay, 4)
    assert tight["maxInFlight"] == 1 and tight["skipHeavyHelpers"]
    assert tight["leaveLlama"] is True
    swap = amp.plan_survive({"diskFreePct": 50, "swapUsedPct": 90}, overlay, 4)
    assert swap["reason"] == "swap_critical_serialize"
    tick = amp.plan_tick(10, 0.9, False, {"kairos": {"minTickMs": 200, "maxTickMs": 5000, "heavySkipPressure": 0.85}})
    assert tick["skipHeavy"] is True
    assert amp.will_decide("construct", "meme")["verdict"] == "deny"
    assert amp.will_decide("curl_health", "8082")["verdict"] == "deny"
    assert amp.will_decide("chat", "user")["verdict"] == "allow"
    orch = amp.plan_orchestra(["caption", "mission", "completion"], {"hivemind": {"neverDualSlot": True}})
    assert orch["dualSlot"] is False
    assert sum(1 for s in orch["serial"] if s["usesLlamaSlot"]) == 1
    bias = amp.sample_bias(0.8, -0.2, enabled=True)
    assert bias["reason"] == "pad_sample_hint"
    off = amp.sample_bias(0.8, 0.8, enabled=False)
    assert off["reason"] == "valence_bias_off"
    cache: dict[str, str] = {}
    k = amp.scope_cache_key("mission:9", "dock")
    cache[k] = "hit"
    assert cache[amp.scope_cache_key("mission:9", "dock")] == "hit"
    assert amp.scope_cache_key("chat:1", "dock") != k
    fr = amp.encode_frame("caption", "mission:1", "north dock")
    dec = amp.decode_frame(fr)
    assert dec and dec["kind"] == "caption" and dec["payload"] == "north dock"
    agg = amp.aggregate_alerts([{"kind": "isolate", "severity": 3}, {"kind": "note", "severity": 1}])
    assert agg["blockRecommend"] is True
    tune = amp.plan_host_tune("llama", 8, True, "mission:1", "prefix")
    assert tune["reason"] == "never_tune_llama"
    gw = amp.plan_host_tune("gateway", 8, False, "mission:1", "prefix")
    assert gw["setAffinity"] is True
    assert "promptCacheKey" in gw


def test_safe_profile_off() -> None:
    overlay = ropt.load_overlay({"runtime_opt": {"enabled": True, "profile": "safe"}})
    assert overlay["flags"]["process_guard"] is False
    assert overlay["flags"]["mlock"] is False
    assert overlay["flags"]["speculative"] is False


def main() -> int:
    test_supervisor_rss_and_health()
    test_process_guard_llama_not_in_kill_group()
    test_speculative_no_second_server()
    test_router_never_dual()
    test_shm_fallback()
    test_mlock_degrade()
    test_safe_profile_off()
    test_real_phoenix_json_keys()
    test_amplifiers()
    print("runtime_opt overlay tests OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
