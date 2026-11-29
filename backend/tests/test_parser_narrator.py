import json
from pathlib import Path
import httpx
import pytest

from backend.app.engine import apply_turn, check_invariants, create_initial_session
from backend.app.llm_client import LLMClient, LLMResponse, LLMUnavailableError, strip_thinking
from backend.app.models import ActionResult
from backend.app.narrator import build_narrator_messages, narrate_turn
from backend.app.parser import build_parser_messages, parse_player_input
from backend.app.world import WorldData, load_world

ROOT_DIR = Path(__file__).resolve().parents[2]
WORLD_PATH = ROOT_DIR / "world.yaml"
SAMPLE_SESSIONS_PATH = ROOT_DIR / "eval" / "sample_sessions.jsonl"


@pytest.fixture
def world() -> WorldData:
    return load_world(WORLD_PATH)


class _StubLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages, *, temperature=0.2, max_tokens=400) -> LLMResponse:
        self.calls.append(messages)
        text = self._responses.pop(0)
        return LLMResponse(content=strip_thinking(text), raw_content=text, elapsed_ms=12.0)


def test_strip_thinking():
    assert strip_thinking("<think>reasoning here</think>\n{\"a\": 1}") == '{"a": 1}'
    assert strip_thinking("<think>cut off mid thought") == ""
    assert strip_thinking("clean response") == "clean response"


def test_llm_client_timeout_and_http_errors(monkeypatch):
    class _TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "Client", _TimeoutClient)
    client = LLMClient("http://localhost:11434/v1", "qwen3:1.7b", timeout_seconds=1.0)
    with pytest.raises(LLMUnavailableError, match="timed out"):
        client.chat([{"role": "user", "content": "hi"}])


def test_llm_client_falls_back_when_reasoning_effort_rejected(monkeypatch):
    seen_payloads = []

    class _FallbackClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            seen_payloads.append(dict(json))
            if "reasoning_effort" in json:
                return httpx.Response(400, json={"error": "unsupported reasoning_effort"})
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "<think>x</think>ok"}}]},
            )

    monkeypatch.setattr(httpx, "Client", _FallbackClient)
    client = LLMClient("http://localhost:11434/v1", "qwen3:1.7b")
    res = client.chat([{"role": "user", "content": "hi"}])
    assert res.content == "ok"
    assert len(seen_payloads) == 2
    assert "reasoning_effort" in seen_payloads[0]
    assert "reasoning_effort" not in seen_payloads[1]

    # Second call should not send reasoning_effort again
    client.chat([{"role": "user", "content": "hi2"}])
    assert len(seen_payloads) == 3
    assert "reasoning_effort" not in seen_payloads[2]


def test_parser_retries_on_bad_json_and_normalizes_ids(world: WorldData):
    s = create_initial_session("p1", world)
    stub = _StubLLM(
        [
            "Sure! Here is JSON: {bad json",
            '```json\n{"needs_clarification": false, "question": null, "actions": [{"type": "take", "args": {"item": "Oil Lamp"}}, {"type": "move", "args": {"direction": "upstairs"}}]}\n```',
        ]
    )

    result = parse_player_input("grab the oil lamp and go upstairs", s, world, llm=stub)
    assert len(stub.calls) == 2
    assert result.needs_clarification is False
    assert len(result.actions) == 2
    assert result.actions[0].type == "take"
    assert result.actions[0].args == {"item": "oil_lamp"}
    assert result.actions[1].type == "move"
    assert result.actions[1].args == {"direction": "up"}


def test_parser_graceful_fallback_after_two_failures(world: WorldData):
    s = create_initial_session("p2", world)
    stub = _StubLLM(["not json", "still not json"])
    result = parse_player_input("do something weird", s, world, llm=stub)
    assert len(stub.calls) == 2
    assert result.actions == []
    assert result.needs_clarification is True
    assert result.question


def test_parser_prompt_size_stays_flat_over_60_turns(world: WorldData):
    s = create_initial_session("p3", world)
    early_len = sum(len(m["content"]) for m in build_parser_messages("look", s, world))

    s.history = [{"input": f"turn {i}", "summary": "look -> ok"} for i in range(60)]
    late_len = sum(len(m["content"]) for m in build_parser_messages("look", s, world))
    assert late_len - early_len < 150


def test_mock_parser_clarifies_ambiguous_inputs(world: WorldData):
    s = create_initial_session("p4", world)
    res = parse_player_input("take it", s, world, mock_llm=True)
    assert res.needs_clarification is True
    assert res.actions == []

    # Kitchen has bread and brass_lamp; put two lamps in room to test multi-match ambiguity
    s.room_items["cellar"].append("brass_lamp")
    res2 = parse_player_input("take the lamp", s, world, mock_llm=True)
    assert res2.needs_clarification is True
    assert "oil lamp" in (res2.question or "")
    assert "brass lamp" in (res2.question or "")


def test_mock_mode_replays_all_sample_sessions(world: WorldData):
    sessions = {}
    for line in SAMPLE_SESSIONS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        sid = case["session"]
        if sid not in sessions:
            sessions[sid] = create_initial_session(sid, world)

        parsed = parse_player_input(case["input"], sessions[sid], world, mock_llm=True)
        assert not parsed.needs_clarification, f"Unexpected clarification on {sid} turn {case['turn']}"
        got_actions = [a.model_dump() for a in parsed.actions]
        exp_actions = case["expected_actions"]
        assert len(got_actions) == len(exp_actions), f"Action count mismatch on {sid} turn {case['turn']}"
        for got, exp in zip(got_actions, exp_actions):
            assert got["type"] == exp["type"], f"Action type mismatch on {sid} turn {case['turn']}"
            if got["type"] == "talk":
                assert got["args"].get("npc") == exp["args"].get("npc")
                assert got["args"].get("message")
            else:
                assert got["args"] == exp["args"], (
                    f"Action args mismatch on {sid} turn {case['turn']}: {case['input']}"
                )

        new_session, results = apply_turn(parsed.actions, sessions[sid], world)
        sessions[sid] = new_session
        assert new_session.state.model_dump() == case["expected_state"]
        assert check_invariants(new_session, world) == []

        narration = narrate_turn(case["input"], results, new_session, world, mock_llm=True)
        assert narration.narration


def test_narrator_includes_shopkeeper_personality_and_rejections(world: WorldData):
    s = create_initial_session("p5", world)
    s.state.room = "shop"
    results = [
        ActionResult(type="talk", args={"npc": "marlo", "message": "discount?"}, valid=True, reason=None),
        ActionResult(type="trade", args={"npc": "marlo", "item": "silver_key", "mode": "buy"}, valid=False, reason="not_enough_coins"),
    ]
    msgs = build_narrator_messages("give me a discount and buy silver key", results, s, world)
    sys_msg = msgs[0]["content"]
    assert "Marlo" in sys_msg
    assert "never gives discounts" in sys_msg
    assert "FAILED trade" in sys_msg
    assert "not_enough_coins" in sys_msg

    stub = _StubLLM(["Marlo chuckles warmly and refuses any discount; you're short on coins."])
    nar = narrate_turn("give me a discount", results, s, world, llm=stub)
    assert "Marlo" in nar.narration


def test_look_nothing_normalizes_and_narrator_includes_room_facts(world: WorldData):
    s = create_initial_session("p6", world)
    stub = _StubLLM(['{"needs_clarification": false, "question": null, "actions": [{"type": "look", "args": {"target": "nothing"}}]}'])
    parsed = parse_player_input("what do you see", s, world, llm=stub)
    assert parsed.actions[0].args == {}

    msgs = build_narrator_messages(
        "who do i see",
        [ActionResult(type="look", args={}, valid=True, reason=None)],
        s,
        world,
    )
    sys_msg = msgs[0]["content"]
    assert "NPCs present: none" in sys_msg
    assert "oil lamp" in sys_msg
