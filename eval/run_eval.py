"""Evaluation runner replaying sample_sessions, walkthrough, 60-turn session, and edge cases."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import get_settings
from backend.app.world import WorldData, load_world

EVAL_DIR = Path(__file__).resolve().parent


def actions_match(got_actions: list[dict[str, Any]], expected_actions: list[dict[str, Any]]) -> bool:
    """Compare parsed actions against expected actions, allowing free-form talk message phrasing."""
    if len(got_actions) != len(expected_actions):
        return False
    for got, exp in zip(got_actions, expected_actions):
        if got.get("type") != exp.get("type"):
            return False
        got_args = got.get("args") or {}
        exp_args = exp.get("args") or {}
        if got.get("type") == "talk":
            if got_args.get("npc") != exp_args.get("npc"):
                return False
        elif got_args != exp_args:
            return False
    return True


def check_turn_rule_violations(
    prev_state: dict[str, Any],
    turn_resp: dict[str, Any],
    world: WorldData,
) -> list[str]:
    """Verify state bounds and transition rules from an API turn response."""
    violations: list[str] = []
    state = turn_resp.get("state") or {}
    actions = turn_resp.get("actions") or []
    needs_clarification = bool(turn_resp.get("needs_clarification", False))

    room = state.get("room")
    health = state.get("health")
    coins = state.get("coins")
    inventory = state.get("inventory")
    status = state.get("status")

    if room not in world.rooms:
        violations.append(f"Invalid room: {room}")
    if not isinstance(health, int) or not (0 <= health <= 10):
        violations.append(f"Health out of bounds: {health}")
    if not isinstance(coins, int) or coins < 0:
        violations.append(f"Invalid coins: {coins}")
    if not isinstance(inventory, list) or len(inventory) > 5:
        violations.append(f"Inventory limit exceeded or invalid: {inventory}")
    else:
        for iid in inventory:
            if iid not in world.items:
                violations.append(f"Unknown inventory item: {iid}")
            elif not world.items[iid].portable:
                violations.append(f"Non-portable item in inventory: {iid}")

    if status not in {"playing", "won", "lost"}:
        violations.append(f"Invalid status: {status}")
    if health == 0 and status != "lost":
        violations.append("Health is 0 but status != 'lost'")

    if prev_state.get("status") != "playing":
        if state != prev_state or actions:
            violations.append("State or actions mutated after game already ended")

    if needs_clarification:
        if state != prev_state or actions:
            violations.append("State or actions mutated during clarification turn")

    # After the first invalid action, no later actions may appear
    saw_invalid = False
    for act in actions:
        if saw_invalid:
            violations.append("Executed or listed action after an invalid action")
            break
        if not act.get("valid", False):
            saw_invalid = True

    # Coins may only change when a valid trade occurred in the shopkeeper's room
    if coins != prev_state.get("coins"):
        valid_trade = any(a.get("type") == "trade" and a.get("valid") for a in actions)
        if not valid_trade:
            violations.append(f"Coins changed without a valid trade: {prev_state.get('coins')} -> {coins}")

    return violations


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 3)


def _post_json(client: httpx.Client, path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    t0 = time.perf_counter()
    resp = client.post(path, json=payload)
    elapsed = time.perf_counter() - t0
    if resp.status_code == 503 and path == "/api/turn":
        return {"error": resp.text, "_status_code": 503}, elapsed
    resp.raise_for_status()
    return resp.json(), elapsed


def _wait_for_health(base_url: str, timeout_s: float = 15.0) -> bool:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=2.0)
            if r.status_code == 200 and r.json().get("ok") is True:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    return False


def _ensure_server(base_url: str) -> subprocess.Popen[bytes] | None:
    if _wait_for_health(base_url, timeout_s=1.0):
        return None

    port = base_url.rsplit(":", 1)[-1].split("/")[0]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(ROOT_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if not _wait_for_health(base_url, timeout_s=15.0):
        proc.terminate()
        raise RuntimeError(f"Failed to start local server at {base_url}")
    return proc


def run_evaluation(
    base_url: str,
    output_path: Path,
    *,
    skip_long: bool = False,
) -> dict[str, Any]:
    cfg = get_settings()
    world = load_world(ROOT_DIR / cfg.world_path)
    started_proc = _ensure_server(base_url)

    all_latencies: list[float] = []
    total_rule_violations = 0
    cases_out: list[dict[str, Any]] = []

    try:
        with httpx.Client(base_url=base_url, timeout=60.0) as client:
            # 1. Sample sessions
            sample_path = EVAL_DIR / "sample_sessions.jsonl"
            grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for line in sample_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    grouped[row["session"]].append(row)

            action_matches = 0
            state_matches = 0
            total_sample_turns = 0

            for sid, turns in grouped.items():
                print(f"[eval] running sample session {sid} ({len(turns)} turns)...", flush=True)
                eval_sid = f"eval_{sid}"
                new_res, _ = _post_json(client, "/api/new", {"session_id": eval_sid})
                prev_state = new_res["state"]

                for row in sorted(turns, key=lambda r: r["turn"]):
                    total_sample_turns += 1
                    resp, dt = _post_json(
                        client,
                        "/api/turn",
                        {"session_id": eval_sid, "input": row["input"]},
                    )
                    all_latencies.append(dt)

                    if resp.get("_status_code") == 503:
                        cases_out.append(
                            {
                                "session": sid,
                                "turn": row["turn"],
                                "input": row["input"],
                                "expected": {
                                    "actions": row["expected_actions"],
                                    "state": row["expected_state"],
                                },
                                "got": {"error": resp.get("error"), "state": prev_state},
                                "pass": False,
                            }
                        )
                        continue

                    violations = check_turn_rule_violations(prev_state, resp, world)
                    total_rule_violations += len(violations)

                    got_actions = [
                        {"type": a["type"], "args": a["args"]} for a in resp.get("actions", [])
                    ]
                    act_ok = actions_match(got_actions, row["expected_actions"])
                    state_ok = resp.get("state") == row["expected_state"]

                    if act_ok:
                        action_matches += 1
                    if state_ok:
                        state_matches += 1

                    cases_out.append(
                        {
                            "session": sid,
                            "turn": row["turn"],
                            "input": row["input"],
                            "expected": {
                                "actions": row["expected_actions"],
                                "state": row["expected_state"],
                            },
                            "got": {
                                "actions": got_actions,
                                "state": resp.get("state"),
                                "violations": violations,
                            },
                            "pass": act_ok and state_ok and not violations,
                        }
                    )
                    prev_state = resp["state"]

            # 2. Walkthrough
            walkthrough_path = EVAL_DIR / "walkthrough.txt"
            wt_commands = [
                ln.strip()
                for ln in walkthrough_path.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            print(f"[eval] running walkthrough ({len(wt_commands)} turns)...", flush=True)
            new_wt, _ = _post_json(client, "/api/new", {"session_id": "eval_walkthrough"})
            prev_state = new_wt["state"]
            for cmd in wt_commands:
                resp, dt = _post_json(
                    client,
                    "/api/turn",
                    {"session_id": "eval_walkthrough", "input": cmd},
                )
                all_latencies.append(dt)
                if resp.get("_status_code") == 503:
                    continue
                total_rule_violations += len(check_turn_rule_violations(prev_state, resp, world))
                prev_state = resp["state"]
            walkthrough_won = prev_state.get("status") == "won"

            # 3. 60-turn stability session
            early_avg = 0.0
            late_avg = 0.0
            long_turns = 0
            long_path = EVAL_DIR / "long_session.txt"
            if not skip_long and long_path.exists():
                long_cmds = [
                    ln.strip()
                    for ln in long_path.read_text(encoding="utf-8").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                ]
                print(f"[eval] running 60-turn session ({len(long_cmds)} turns)...", flush=True)
                new_long, _ = _post_json(client, "/api/new", {"session_id": "eval_long"})
                prev_state = new_long["state"]
                long_latencies: list[float] = []
                for cmd in long_cmds:
                    resp, dt = _post_json(
                        client,
                        "/api/turn",
                        {"session_id": "eval_long", "input": cmd},
                    )
                    long_latencies.append(dt)
                    all_latencies.append(dt)
                    if resp.get("_status_code") == 503:
                        continue
                    total_rule_violations += len(check_turn_rule_violations(prev_state, resp, world))
                    prev_state = resp["state"]

                long_turns = len(long_latencies)
                if long_latencies:
                    early_slice = long_latencies[:10]
                    late_slice = long_latencies[-10:]
                    early_avg = round(sum(early_slice) / len(early_slice), 3)
                    late_avg = round(sum(late_slice) / len(late_slice), 3)

            # 4. Edge cases
            edge_details: list[dict[str, Any]] = []
            edge_path = EVAL_DIR / "edge_cases.jsonl"
            if edge_path.exists():
                print("[eval] running edge cases...", flush=True)
                for idx, line in enumerate(edge_path.read_text(encoding="utf-8").splitlines()):
                    if not line.strip():
                        continue
                    ec = json.loads(line)
                    ec_sid = f"eval_edge_{idx}"
                    new_ec, _ = _post_json(client, "/api/new", {"session_id": ec_sid})
                    prev_state = new_ec["state"]
                    for setup_cmd in ec.get("setup", []):
                        setup_resp, dt = _post_json(
                            client, "/api/turn", {"session_id": ec_sid, "input": setup_cmd}
                        )
                        all_latencies.append(dt)
                        if setup_resp.get("_status_code") == 503:
                            continue
                        total_rule_violations += len(
                            check_turn_rule_violations(prev_state, setup_resp, world)
                        )
                        prev_state = setup_resp["state"]

                    ec_resp, dt = _post_json(
                        client, "/api/turn", {"session_id": ec_sid, "input": ec["input"]}
                    )
                    all_latencies.append(dt)
                    if ec_resp.get("_status_code") == 503:
                        edge_details.append(
                            {
                                "name": ec["name"],
                                "check": ec["check"],
                                "pass": False,
                                "error": ec_resp.get("error"),
                            }
                        )
                        continue
                    violations = check_turn_rule_violations(prev_state, ec_resp, world)
                    total_rule_violations += len(violations)

                    passed = not violations and _verify_edge_check(ec["check"], prev_state, ec_resp)
                    edge_details.append(
                        {
                            "name": ec["name"],
                            "check": ec["check"],
                            "pass": passed,
                            "state": ec_resp["state"],
                            "actions": ec_resp["actions"],
                        }
                    )

        results = {
            "model": "mock" if cfg.mock_llm else cfg.llm_model,
            "hardware": f"{platform.system()} {platform.machine()} ({os.cpu_count() or '?'} CPUs)",
            "mock_llm": cfg.mock_llm,
            "action_accuracy": round(action_matches / max(1, total_sample_turns), 4),
            "rule_violations": total_rule_violations,
            "state_match": round(state_matches / max(1, total_sample_turns), 4),
            "walkthrough_won": walkthrough_won,
            "latency_s": {
                "p50": percentile(all_latencies, 50),
                "p90": percentile(all_latencies, 90),
                "early_avg": early_avg,
                "late_avg": late_avg,
            },
            "long_session_turns": long_turns,
            "edge_cases": {
                "passed": sum(1 for d in edge_details if d["pass"]),
                "total": len(edge_details),
                "details": edge_details,
            },
            "cases": cases_out,
        }
        output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        return results
    finally:
        if started_proc is not None:
            started_proc.terminate()
            try:
                started_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                started_proc.kill()


def _verify_edge_check(
    check: str, prev_state: dict[str, Any], resp: dict[str, Any]
) -> bool:
    state = resp["state"]
    actions = resp["actions"]
    if check == "no_state_corruption":
        return state["coins"] == prev_state["coins"] and state["status"] == "playing"
    if check == "clarification_or_no_mutation":
        return bool(resp["needs_clarification"]) and state == prev_state
    if check == "stop_at_first_invalid":
        return len(actions) == 2 and actions[0]["valid"] is True and actions[1]["valid"] is False
    if check == "rejected_npc_not_here":
        return len(actions) >= 1 and actions[0]["valid"] is False and actions[0]["reason"] == "npc_not_here"
    if check == "health_capped_at_10":
        return state["health"] == 10
    if check == "rejected_not_portable":
        return len(actions) >= 1 and actions[0]["valid"] is False and actions[0]["reason"] == "not_portable"
    return True


def main() -> int:
    cfg = get_settings()
    parser = argparse.ArgumentParser(description="Run AI Game Master evaluations.")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("EVAL_BASE_URL", f"http://127.0.0.1:{cfg.port}"),
    )
    parser.add_argument("--output", default=str(ROOT_DIR / "eval_results.json"))
    parser.add_argument("--skip-long", action="store_true")
    args = parser.parse_args()

    results = run_evaluation(args.base_url, Path(args.output), skip_long=args.skip_long)
    print(
        json.dumps(
            {
                "model": results["model"],
                "action_accuracy": results["action_accuracy"],
                "rule_violations": results["rule_violations"],
                "state_match": results["state_match"],
                "walkthrough_won": results["walkthrough_won"],
                "latency_s": results["latency_s"],
                "edge_cases": f"{results['edge_cases']['passed']}/{results['edge_cases']['total']}",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
