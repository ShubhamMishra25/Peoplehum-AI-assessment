import json
from pathlib import Path
import pytest

from backend.app.engine import (
    MAX_HEALTH,
    MAX_INVENTORY,
    apply_turn,
    check_invariants,
    create_initial_session,
)
from backend.app.models import ActionInput
from backend.app.state_store import SessionStore
from backend.app.world import WorldData, load_world

ROOT_DIR = Path(__file__).resolve().parents[2]
WORLD_PATH = ROOT_DIR / "world.yaml"
SAMPLE_SESSIONS_PATH = ROOT_DIR / "eval" / "sample_sessions.jsonl"


@pytest.fixture
def world() -> WorldData:
    return load_world(WORLD_PATH)


def _act(action_type: str, **args) -> ActionInput:
    return ActionInput(type=action_type, args=args)  # type: ignore[arg-type]


def test_load_world_structure(world: WorldData):
    assert len(world.rooms) == 8
    assert len(world.items) == 12
    assert world.start.room == "cellar"
    assert world.shopkeeper.id == "marlo"
    assert world.win.room == "lantern_room"
    assert world.win.required_flags == ("beacon_lit",)


def test_load_world_missing_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_world(tmp_path / "missing.yaml")


def test_movement_valid_and_invalid(world: WorldData):
    s = create_initial_session("t1", world)

    s, res = apply_turn([_act("move", direction="north")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "no_exit"
    assert s.state.room == "cellar"

    s, res = apply_turn([_act("move", direction="up")], s, world)
    assert res[0].valid is True
    assert s.state.room == "kitchen"

    # Moving by destination room name/id also works
    s, res = apply_turn([_act("move", room="cellar")], s, world)
    assert res[0].valid is True
    assert s.state.room == "cellar"


def test_locked_door_and_permanent_unlock(world: WorldData):
    s = create_initial_session("t2", world)
    s, _ = apply_turn([_act("move", direction="up"), _act("move", direction="north")], s, world)
    assert s.state.room == "hall"

    # Locked without key
    s, res = apply_turn([_act("move", direction="up")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "exit_locked"
    assert s.state.room == "hall"

    # Buy iron_key and unlock
    s, _ = apply_turn(
        [
            _act("move", direction="east"),
            _act("trade", npc="marlo", item="iron_key", mode="buy"),
            _act("move", direction="west"),
            _act("use", item="iron_key", target="door"),
        ],
        s,
        world,
    )
    assert s.state.flags["tower_stairs_unlocked"] is True
    assert "iron_key" in s.state.inventory  # key is not consumed

    # Can move up, down, and back up without needing to unlock again
    s, res = apply_turn([_act("move", direction="up")], s, world)
    assert res[0].valid is True
    assert s.state.room == "tower_stairs"
    s, res = apply_turn([_act("move", direction="down"), _act("move", direction="up")], s, world)
    assert all(r.valid for r in res)
    assert s.state.room == "tower_stairs"


def test_inventory_take_drop_limit_and_non_portable(world: WorldData):
    s = create_initial_session("t3", world)

    # Not an item
    s, res = apply_turn([_act("take", item="marlo")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "not_an_item"

    # Not in room
    s, res = apply_turn([_act("take", item="bread")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "item_not_in_room"

    # Fill inventory to 5
    s, _ = apply_turn(
        [
            _act("take", item="oil_lamp"),
            _act("take", item="rope"),
            _act("move", direction="up"),
            _act("take", item="bread"),
            _act("take", item="brass_lamp"),
            _act("move", direction="north"),
            _act("take", item="wooden_shield"),
        ],
        s,
        world,
    )
    assert len(s.state.inventory) == MAX_INVENTORY

    # Buying 6th item rejected with inventory_full
    s, res = apply_turn(
        [
            _act("move", direction="east"),
            _act("trade", npc="marlo", item="iron_key", mode="buy"),
        ],
        s,
        world,
    )
    assert res[1].valid is False
    assert res[1].reason == "inventory_full"

    # Drop works
    s, res = apply_turn([_act("drop", item="rope")], s, world)
    assert res[0].valid is True
    assert "rope" not in s.state.inventory
    assert "rope" in s.room_items["shop"]

    # Non-portable item rejected
    s.state.room = "lantern_room"
    s, res = apply_turn([_act("take", item="old_beacon")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "not_portable"
    assert check_invariants(s, world) == []


def test_health_damage_heal_cap_and_death(world: WorldData):
    s = create_initial_session("t4", world)
    s.unlocked_exits["hall"] = ["up"]

    # Take bread, go to hall, enter tower_stairs (-1 HP)
    s, _ = apply_turn(
        [
            _act("move", direction="up"),
            _act("take", item="bread"),
            _act("move", direction="north"),
            _act("move", direction="up"),
        ],
        s,
        world,
    )
    assert s.state.health == 9

    # Eat bread (+2 HP, capped at 10, consumed)
    s, res = apply_turn([_act("use", item="bread")], s, world)
    assert res[0].valid is True
    assert s.state.health == MAX_HEALTH
    assert "bread" not in s.state.inventory
    assert "bread" in s.consumed_items
    assert check_invariants(s, world) == []

    # Repeatedly enter tower_stairs until health hits 0 -> game lost
    for _ in range(10):
        s, _ = apply_turn([_act("move", direction="down"), _act("move", direction="up")], s, world)
    assert s.state.health == 0
    assert s.state.status == "lost"

    # Further turns do nothing when game is over
    s_after, res_after = apply_turn([_act("move", direction="down")], s, world)
    assert res_after == []
    assert s_after.state == s.state


def test_trading_buy_sell_and_bounds(world: WorldData):
    s = create_initial_session("t5", world)

    # Cannot trade outside shop
    s, res = apply_turn([_act("trade", npc="marlo", item="iron_key", mode="buy")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "no_shopkeeper"

    # Go to shop with brass_lamp (value 6 -> sells for 3)
    s, _ = apply_turn(
        [
            _act("move", direction="up"),
            _act("take", item="brass_lamp"),
            _act("move", direction="north"),
            _act("move", direction="east"),
        ],
        s,
        world,
    )
    assert s.state.coins == 5

    # Cannot afford silver_key (costs 6)
    s, res = apply_turn([_act("trade", npc="marlo", item="silver_key", mode="buy")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "not_enough_coins"
    assert s.state.coins == 5

    # Sell brass_lamp (+3 coins -> 8), buy silver_key (-6 coins -> 2)
    s, res = apply_turn(
        [
            _act("trade", npc="marlo", item="brass_lamp", mode="sell"),
            _act("trade", npc="marlo", item="silver_key", mode="buy"),
        ],
        s,
        world,
    )
    assert all(r.valid for r in res)
    assert s.state.coins == 2
    assert "brass_lamp" in s.shop_stock
    assert "silver_key" in s.state.inventory
    assert "silver_key" not in s.shop_stock

    # Cannot buy item not in stock anymore
    s, res = apply_turn([_act("trade", npc="marlo", item="silver_key", mode="buy")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "not_in_stock"
    assert check_invariants(s, world) == []


def test_beacon_order_and_win(world: WorldData):
    s = create_initial_session("t6", world)
    s.state.room = "lantern_room"
    s.state.inventory = ["lantern_oil", "matches"]
    s.room_items["library"].remove("lantern_oil")
    del s.shop_stock["matches"]

    # Matches before oil fails
    s, res = apply_turn([_act("use", item="matches", target="old_beacon")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "needs_oil_first"
    assert s.state.status == "playing"

    # Oil then matches wins
    s, res = apply_turn(
        [
            _act("use", item="lantern_oil", target="old_beacon"),
            _act("use", item="matches", target="old_beacon"),
        ],
        s,
        world,
    )
    assert all(r.valid for r in res)
    assert s.state.flags["oil_applied"] is True
    assert s.state.flags["beacon_lit"] is True
    assert s.state.status == "won"
    assert "lantern_oil" not in s.state.inventory
    assert "matches" not in s.state.inventory
    assert check_invariants(s, world) == []


def test_multi_action_stops_at_first_failure(world: WorldData):
    s = create_initial_session("t7", world)
    s, res = apply_turn(
        [
            _act("take", item="oil_lamp"),
            _act("move", direction="north"),  # invalid in cellar
            _act("take", item="rope"),        # must NOT run
        ],
        s,
        world,
    )
    assert len(res) == 2
    assert res[0].valid is True
    assert res[1].valid is False
    assert res[1].reason == "no_exit"
    assert s.state.inventory == ["oil_lamp"]
    assert "rope" in s.room_items["cellar"]


def test_talk_and_look_rules(world: WorldData):
    s = create_initial_session("t8", world)

    s, res = apply_turn([_act("talk", npc="marlo", message="hi")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "npc_not_here"

    # Talking to Marlo inside the shop succeeds
    s.state.room = "shop"
    s, res = apply_turn([_act("talk", npc="marlo", message="hello")], s, world)
    assert res[0].valid is True

    # Talking to a nonexistent NPC inside the shop fails
    s, res = apply_turn([_act("talk", npc="ghost", message="hello")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "npc_not_here"

    s, res = apply_turn([_act("look")], s, world)
    assert res[0].valid is True

    s, res = apply_turn([_act("look", target="marlo")], s, world)
    assert res[0].valid is True

    s, res = apply_turn([_act("look", target="nonexistent")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "target_not_found"

    s_before = s.state.model_copy(deep=True)
    s, res = apply_turn([_act("inventory")], s, world)
    assert res[0].valid is True
    assert s.state == s_before


def test_drop_use_and_sell_edge_cases(world: WorldData):
    s = create_initial_session("t9", world)

    # Drop item not held
    s, res = apply_turn([_act("drop", item="oil_lamp")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "item_not_in_inventory"

    # Use item not held
    s, res = apply_turn([_act("use", item="bread")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "item_not_in_inventory"

    # Use item with no effect
    s, _ = apply_turn([_act("take", item="rope")], s, world)
    s, res = apply_turn([_act("use", item="rope")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "cannot_use"

    # Sell item not held in shop
    s.state.room = "shop"
    s, res = apply_turn([_act("trade", npc="marlo", item="bread", mode="sell")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "item_not_in_inventory"

    # Unlocking an already-unlocked door is rejected cleanly
    s.state.room = "hall"
    s.state.inventory.append("iron_key")
    del s.shop_stock["iron_key"]
    s, res = apply_turn([_act("use", item="iron_key", target="door")], s, world)
    assert res[0].valid is True
    s, res = apply_turn([_act("use", item="iron_key", target="door")], s, world)
    assert res[0].valid is False
    assert res[0].reason == "already_unlocked"
    assert check_invariants(s, world) == []


def test_world_validation_catches_duplicate_item(tmp_path: Path):
    bad_world = tmp_path / "bad_world.yaml"
    bad_world.write_text(
        """
start: { room: r1, health: 10, coins: 5, inventory: [] }
rooms:
  r1: { name: R1, exits: {}, items: [i1] }
items:
  i1: { name: Item 1, portable: true, value: 2 }
shopkeeper:
  id: sk
  name: SK
  room: r1
  stock: { i1: 2 }
win: { room: r1, requires: { flag: done } }
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="placed in both"):
        load_world(bad_world)


def test_session_store_persistence_and_safety(world: WorldData, tmp_path: Path):
    store1 = SessionStore(tmp_path)
    s = store1.create("s_persist", world)
    s, _ = apply_turn([_act("take", item="oil_lamp")], s, world)
    store1.save(s)

    # New store instance simulates app restart
    store2 = SessionStore(tmp_path)
    loaded = store2.get("s_persist")
    assert loaded is not None
    assert loaded.state.inventory == ["oil_lamp"]
    assert store2.list_sessions() == ["s_persist"]
    assert store2.get("unknown") is None

    with pytest.raises(ValueError):
        store2.get("../etc/passwd")


def test_replay_all_sample_sessions(world: WorldData):
    """Every turn in eval/sample_sessions.jsonl matches engine state and preserves invariants."""
    sessions = {}
    for line in SAMPLE_SESSIONS_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        sid = case["session"]
        if sid not in sessions:
            sessions[sid] = create_initial_session(sid, world)

        actions = [ActionInput(**a) for a in case["expected_actions"]]
        new_session, results = apply_turn(actions, sessions[sid], world)
        sessions[sid] = new_session

        if case.get("expected_valid", True):
            assert all(r.valid for r in results), f"{sid} turn {case['turn']} failed: {results}"
        else:
            assert any(not r.valid for r in results), f"{sid} turn {case['turn']} unexpectedly passed"
            assert results[-1].reason == case["expected_reason"]

        assert new_session.state.model_dump() == case["expected_state"], (
            f"State mismatch in {sid} turn {case['turn']}"
        )
        assert check_invariants(new_session, world) == []
