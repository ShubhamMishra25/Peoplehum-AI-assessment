from pathlib import Path

from backend.app.world import load_world
from eval.run_eval import actions_match, check_turn_rule_violations, percentile

ROOT_DIR = Path(__file__).resolve().parents[2]


def test_actions_match_allows_talk_phrasing_variation():
    assert actions_match(
        [{"type": "talk", "args": {"npc": "marlo", "message": "what he sells"}}],
        [{"type": "talk", "args": {"npc": "marlo", "message": "what do you sell"}}],
    )
    assert not actions_match(
        [{"type": "take", "args": {"item": "oil_lamp"}}],
        [{"type": "take", "args": {"item": "rope"}}],
    )


def test_check_turn_rule_violations_catches_broken_invariants():
    world = load_world(ROOT_DIR / "world.yaml")
    prev = {
        "room": "cellar",
        "inventory": [],
        "health": 10,
        "coins": 5,
        "flags": {},
        "status": "playing",
    }

    # Valid no-op
    ok_resp = {"actions": [{"type": "look", "args": {}, "valid": True, "reason": None}], "needs_clarification": False, "state": prev}
    assert check_turn_rule_violations(prev, ok_resp, world) == []

    # Coins changed without trade + inventory > 5
    bad_resp = {
        "actions": [{"type": "look", "args": {}, "valid": True, "reason": None}],
        "needs_clarification": False,
        "state": {
            "room": "cellar",
            "inventory": ["oil_lamp", "rope", "bread", "brass_lamp", "wooden_shield", "iron_key"],
            "health": 10,
            "coins": 99,
            "flags": {},
            "status": "playing",
        },
    }
    violations = check_turn_rule_violations(prev, bad_resp, world)
    assert any("Inventory" in v for v in violations)
    assert any("Coins changed" in v for v in violations)

    # Action listed after invalid action
    bad_seq = {
        "actions": [
            {"type": "move", "args": {"direction": "north"}, "valid": False, "reason": "no_exit"},
            {"type": "take", "args": {"item": "oil_lamp"}, "valid": True, "reason": None},
        ],
        "needs_clarification": False,
        "state": prev,
    }
    assert any("after an invalid action" in v for v in check_turn_rule_violations(prev, bad_seq, world))


def test_percentile():
    assert percentile([], 50) == 0.0
    assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 50) == 3.0
    assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 90) == 5.0
