import asyncio
import json
from pathlib import Path
import httpx

from backend.app.config import Settings
from backend.app.llm_client import LLMUnavailableError
from backend.app.main import create_app

ROOT_DIR = Path(__file__).resolve().parents[2]


def _make_app(tmp_path: Path, *, mock_llm: bool = True):
    settings = Settings(
        mock_llm=mock_llm,
        world_path=str(ROOT_DIR / "world.yaml"),
        state_dir=str(tmp_path / "sessions"),
        log_file=str(tmp_path / "logs" / "turns.jsonl"),
    )
    return create_app(settings)


async def _req(app, method: str, path: str, **kwargs) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, path, **kwargs)


def test_new_and_turn_contract_mock_mode(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=True)

    r_new = asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "g1"}))
    assert r_new.status_code == 200
    assert r_new.json() == {
        "state": {
            "room": "cellar",
            "inventory": [],
            "health": 10,
            "coins": 5,
            "flags": {},
            "status": "playing",
        }
    }

    # Multi-action turn
    r_turn = asyncio.run(
        _req(app, "POST", "/api/turn", json={"session_id": "g1", "input": "take the oil lamp and go up"})
    )
    assert r_turn.status_code == 200
    body = r_turn.json()
    assert set(body.keys()) == {"narration", "actions", "needs_clarification", "state"}
    assert body["needs_clarification"] is False
    assert body["actions"] == [
        {"type": "take", "args": {"item": "oil_lamp"}, "valid": True, "reason": None},
        {"type": "move", "args": {"direction": "up"}, "valid": True, "reason": None},
    ]
    assert body["state"] == {
        "room": "kitchen",
        "inventory": ["oil_lamp"],
        "health": 10,
        "coins": 5,
        "flags": {},
        "status": "playing",
    }

    # Invalid action returns 200 with valid=False
    r_bad = asyncio.run(_req(app, "POST", "/api/turn", json={"session_id": "g1", "input": "go east"}))
    assert r_bad.status_code == 200
    assert r_bad.json()["actions"] == [
        {"type": "move", "args": {"direction": "east"}, "valid": False, "reason": "no_exit"}
    ]
    assert r_bad.json()["state"]["room"] == "kitchen"

    # Clarification leaves state unchanged and returns empty actions
    r_clar = asyncio.run(_req(app, "POST", "/api/turn", json={"session_id": "g1", "input": "take it"}))
    assert r_clar.status_code == 200
    assert r_clar.json()["needs_clarification"] is True
    assert r_clar.json()["actions"] == []
    assert r_clar.json()["state"]["room"] == "kitchen"

    # Replacing session via /api/new resets state
    r_reset = asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "g1"}))
    assert r_reset.status_code == 200
    assert r_reset.json()["state"]["room"] == "cellar"
    assert r_reset.json()["state"]["inventory"] == []


def test_api_error_contract(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=True)

    # Malformed JSON -> 400 with {"error": "..."}
    r_malformed = asyncio.run(
        _req(
            app,
            "POST",
            "/api/new",
            content=b"{bad json",
            headers={"Content-Type": "application/json"},
        )
    )
    assert r_malformed.status_code == 400
    assert "error" in r_malformed.json()

    # Missing fields -> 400 with {"error": "..."}
    r_missing = asyncio.run(_req(app, "POST", "/api/turn", json={"session_id": "g1"}))
    assert r_missing.status_code == 400
    assert "error" in r_missing.json()

    # Invalid session_id -> 400 with {"error": "..."}
    r_bad_sid = asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "../bad"}))
    assert r_bad_sid.status_code == 400
    assert "error" in r_bad_sid.json()

    # Unknown session_id on /api/turn -> 404 with {"error": "..."}
    r_unknown = asyncio.run(
        _req(app, "POST", "/api/turn", json={"session_id": "does_not_exist", "input": "look"})
    )
    assert r_unknown.status_code == 404
    assert "error" in r_unknown.json()


def test_turn_after_game_ended_is_noop(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=True)
    asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "win1"}))

    # Force won state via store to test post-game behavior directly
    svc = app.state.services
    sess = svc.store.get("win1")
    sess.state.status = "won"
    sess.state.room = "lantern_room"
    sess.state.flags["beacon_lit"] = True
    svc.store.save(sess)

    r_after = asyncio.run(_req(app, "POST", "/api/turn", json={"session_id": "win1", "input": "go down"}))
    assert r_after.status_code == 200
    body = r_after.json()
    assert body["actions"] == []
    assert body["needs_clarification"] is False
    assert "already over" in body["narration"].lower()
    assert body["state"]["status"] == "won"
    assert body["state"]["room"] == "lantern_room"


def test_llm_unavailable_returns_503_and_preserves_state(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=False)
    asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "fail1"}))

    class _FailingLLM:
        def chat(self, *args, **kwargs):
            raise LLMUnavailableError("timed out")

    app.state.services.llm = _FailingLLM()

    r_fail = asyncio.run(
        _req(app, "POST", "/api/turn", json={"session_id": "fail1", "input": "take the oil lamp"})
    )
    assert r_fail.status_code == 503
    assert "error" in r_fail.json()

    # State on disk must remain untouched
    sess = app.state.services.store.get("fail1")
    assert sess.state.room == "cellar"
    assert sess.state.inventory == []


def test_narrator_failure_returns_503_and_rolls_back_state(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=False)
    asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "fail2"}))

    class _ParserOkNarratorFailsLLM:
        def __init__(self):
            self.calls = 0

        def chat(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                from backend.app.llm_client import LLMResponse

                payload = json.dumps(
                    {
                        "needs_clarification": False,
                        "question": None,
                        "actions": [{"type": "take", "args": {"item": "oil_lamp"}}],
                    }
                )
                return LLMResponse(content=payload, raw_content=payload, elapsed_ms=5.0)
            raise LLMUnavailableError("narrator timed out")

    app.state.services.llm = _ParserOkNarratorFailsLLM()

    r_fail = asyncio.run(
        _req(app, "POST", "/api/turn", json={"session_id": "fail2", "input": "take the oil lamp"})
    )
    assert r_fail.status_code == 503
    sess = app.state.services.store.get("fail2")
    assert sess.state.inventory == []  # Never half-changed on disk!


def test_save_load_and_debug_logs(tmp_path: Path):
    app = _make_app(tmp_path, mock_llm=True)
    asyncio.run(_req(app, "POST", "/api/new", json={"session_id": "main_slot"}))
    asyncio.run(
        _req(app, "POST", "/api/turn", json={"session_id": "main_slot", "input": "take the oil lamp"})
    )

    r_save = asyncio.run(
        _req(app, "POST", "/api/save", json={"session_id": "main_slot", "save_id": "backup_slot"})
    )
    assert r_save.status_code == 200
    assert r_save.json()["session_id"] == "backup_slot"
    assert r_save.json()["state"]["inventory"] == ["oil_lamp"]

    r_list = asyncio.run(_req(app, "GET", "/api/sessions"))
    assert r_list.status_code == 200
    ids = [s["session_id"] for s in r_list.json()["sessions"]]
    assert "main_slot" in ids
    assert "backup_slot" in ids

    r_detail = asyncio.run(_req(app, "GET", "/api/session/backup_slot"))
    assert r_detail.status_code == 200
    assert r_detail.json()["room_name"] == "Damp Cellar"
    assert r_detail.json()["inventory_details"][0]["id"] == "oil_lamp"

    r_logs = asyncio.run(_req(app, "GET", "/api/session/main_slot/logs"))
    assert r_logs.status_code == 200
    logs = r_logs.json()["logs"]
    assert len(logs) == 1
    assert logs[0]["input"] == "take the oil lamp"
    assert logs[0]["validation_results"][0]["valid"] is True
