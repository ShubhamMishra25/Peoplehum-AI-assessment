from __future__ import annotations

from typing import Callable
from backend.app.models import ActionInput, ActionResult, GameState, SessionState
from backend.app.world import WorldData

MAX_INVENTORY = 5
MAX_HEALTH = 10
MIN_HEALTH = 0

_GENERIC_DOOR_TARGETS = frozenset({"door", "hatch", "lock", "exit", "stairs", "gate"})


def _norm(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    return text if text else None


def create_initial_session(session_id: str, world: WorldData) -> SessionState:
    """Create a fresh SessionState from world.yaml start configuration."""
    return SessionState(
        session_id=session_id,
        state=GameState(
            room=world.start.room,
            inventory=list(world.start.inventory),
            health=world.start.health,
            coins=world.start.coins,
            flags={},
            status="playing",
        ),
        room_items={rid: list(room.items) for rid, room in world.rooms.items()},
        shop_stock=dict(world.shopkeeper.stock),
        unlocked_exits={},
        consumed_items=[],
        history=[],
    )


def _check_win_loss(session: SessionState, world: WorldData) -> None:
    if session.state.health <= MIN_HEALTH:
        session.state.health = MIN_HEALTH
        session.state.status = "lost"
        return

    if session.state.room == world.win.room and all(
        session.state.flags.get(flag, False) for flag in world.win.required_flags
    ):
        session.state.status = "won"


def _resolve_exit_direction(
    session: SessionState, world: WorldData, direction: str | None, target_room: str | None
) -> str | None:
    room = world.rooms[session.state.room]
    if direction:
        if direction in room.exits:
            return direction
        for exit_dir, dest_id in room.exits.items():
            if dest_id.lower() == direction or world.rooms[dest_id].name.lower() == direction:
                return exit_dir
    if target_room:
        for exit_dir, dest_id in room.exits.items():
            if dest_id.lower() == target_room or world.rooms[dest_id].name.lower() == target_room:
                return exit_dir
    return None


def _validate_move(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    direction = _norm(action.args.get("direction"))
    target_room = _norm(action.args.get("room"))
    exit_dir = _resolve_exit_direction(session, world, direction, target_room)
    if exit_dir is None:
        return False, "no_exit"

    room = world.rooms[session.state.room]
    if exit_dir in room.locked and exit_dir not in session.unlocked_exits.get(room.id, []):
        return False, "exit_locked"

    dest_id = room.exits[exit_dir]
    session.state.room = dest_id

    dest_room = world.rooms[dest_id]
    if dest_room.on_enter_damage > 0:
        session.state.health = max(MIN_HEALTH, session.state.health - dest_room.on_enter_damage)

    return True, None


def _validate_take(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    item_id = _norm(action.args.get("item"))
    if not item_id or item_id not in world.items:
        return False, "not_an_item"

    room_items = session.room_items.get(session.state.room, [])
    if item_id not in room_items:
        return False, "item_not_in_room"

    if not world.items[item_id].portable:
        return False, "not_portable"

    if len(session.state.inventory) >= MAX_INVENTORY:
        return False, "inventory_full"

    room_items.remove(item_id)
    session.state.inventory.append(item_id)
    return True, None


def _validate_drop(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    item_id = _norm(action.args.get("item"))
    if not item_id or item_id not in world.items:
        return False, "not_an_item"

    if item_id not in session.state.inventory:
        return False, "item_not_in_inventory"

    session.state.inventory.remove(item_id)
    session.room_items.setdefault(session.state.room, []).append(item_id)
    return True, None


def _consume_item(session: SessionState, item_id: str) -> None:
    session.state.inventory.remove(item_id)
    session.consumed_items.append(item_id)


def _try_unlock_exit(
    item_id: str, target: str | None, session: SessionState, world: WorldData
) -> tuple[bool, str | None] | None:
    room = world.rooms[session.state.room]
    matching_dirs = [
        exit_dir for exit_dir, key_id in room.locked.items() if key_id == item_id
    ]
    if not matching_dirs:
        return None

    for exit_dir in matching_dirs:
        dest_id = room.exits[exit_dir]
        dest_name = world.rooms[dest_id].name.lower()
        valid_targets = _GENERIC_DOOR_TARGETS | {exit_dir.lower(), dest_id.lower(), dest_name}
        if target is None or target in valid_targets:
            unlocked = session.unlocked_exits.setdefault(room.id, [])
            if exit_dir in unlocked:
                return False, "already_unlocked"
            unlocked.append(exit_dir)
            session.state.flags[f"{dest_id}_unlocked"] = True
            return True, None

    return False, "invalid_target"


def _validate_use(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    item_id = _norm(action.args.get("item"))
    target = _norm(action.args.get("target"))

    if not item_id or item_id not in world.items:
        return False, "not_an_item"
    if item_id not in session.state.inventory:
        return False, "item_not_in_inventory"

    item_def = world.items[item_id]

    unlock_result = _try_unlock_exit(item_id, target, session, world)
    if unlock_result is not None:
        return unlock_result

    if item_def.heal > 0 and (target is None or target == item_id):
        session.state.health = min(MAX_HEALTH, session.state.health + item_def.heal)
        if item_def.consumable:
            _consume_item(session, item_id)
        return True, None

    room_items = session.room_items.get(session.state.room, [])
    beacon_aliases = {"old_beacon", "beacon"}
    if "old_beacon" in room_items and target in beacon_aliases:
        if item_id == "lantern_oil":
            if session.state.flags.get("oil_applied"):
                return False, "already_oiled"
            session.state.flags["oil_applied"] = True
            if item_def.consumable:
                _consume_item(session, item_id)
            return True, None

        if item_id == "matches":
            if not session.state.flags.get("oil_applied"):
                return False, "needs_oil_first"
            session.state.flags["beacon_lit"] = True
            if item_def.consumable:
                _consume_item(session, item_id)
            return True, None

    return False, "cannot_use"


def _validate_trade(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    npc = _norm(action.args.get("npc"))
    item_id = _norm(action.args.get("item"))
    mode = _norm(action.args.get("mode"))

    if session.state.room != world.shopkeeper.room:
        return False, "no_shopkeeper"

    sk_aliases = {world.shopkeeper.id.lower(), world.shopkeeper.name.lower()}
    if npc and npc not in sk_aliases:
        return False, "npc_not_here"

    if mode == "buy":
        if not item_id or item_id not in session.shop_stock:
            return False, "not_in_stock"
        price = session.shop_stock[item_id]
        if len(session.state.inventory) >= MAX_INVENTORY:
            return False, "inventory_full"
        if session.state.coins < price:
            return False, "not_enough_coins"

        session.state.coins -= price
        del session.shop_stock[item_id]
        session.state.inventory.append(item_id)
        return True, None

    if mode == "sell":
        if not item_id or item_id not in world.items:
            return False, "not_an_item"
        if item_id not in session.state.inventory:
            return False, "item_not_in_inventory"

        sell_price = world.items[item_id].value // 2
        session.state.inventory.remove(item_id)
        session.shop_stock[item_id] = world.items[item_id].value
        session.state.coins += sell_price
        return True, None

    return False, "invalid_trade_mode"


def _validate_talk(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    npc = _norm(action.args.get("npc"))
    if session.state.room != world.shopkeeper.room:
        return False, "npc_not_here"

    sk_aliases = {world.shopkeeper.id.lower(), world.shopkeeper.name.lower()}
    if npc and npc not in sk_aliases:
        return False, "npc_not_here"

    return True, None


def _validate_look(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    target = _norm(action.args.get("target"))
    if not target or target in {"around", "room", session.state.room.lower()}:
        return True, None

    room = world.rooms[session.state.room]
    room_items = session.room_items.get(session.state.room, [])
    valid_targets = set(room_items) | set(session.state.inventory) | set(room.exits.keys())
    if session.state.room == world.shopkeeper.room:
        valid_targets |= {world.shopkeeper.id.lower(), world.shopkeeper.name.lower()}
    if room.locked:
        valid_targets |= _GENERIC_DOOR_TARGETS

    if target in valid_targets:
        return True, None
    return False, "target_not_found"


def _validate_inventory(
    action: ActionInput, session: SessionState, world: WorldData
) -> tuple[bool, str | None]:
    return True, None


_VALIDATORS: dict[str, Callable[[ActionInput, SessionState, WorldData], tuple[bool, str | None]]] = {
    "move": _validate_move,
    "take": _validate_take,
    "drop": _validate_drop,
    "use": _validate_use,
    "trade": _validate_trade,
    "talk": _validate_talk,
    "look": _validate_look,
    "inventory": _validate_inventory,
}


def apply_turn(
    actions: list[ActionInput], session: SessionState, world: WorldData
) -> tuple[SessionState, list[ActionResult]]:
    """Validate and apply actions sequentially, stopping at the first invalid action."""
    if session.state.status != "playing":
        return session.model_copy(deep=True), []

    working = session.model_copy(deep=True)
    results: list[ActionResult] = []

    for action in actions:
        validator = _VALIDATORS.get(action.type)
        if validator is None:
            results.append(
                ActionResult(
                    type=action.type,
                    args=action.args,
                    valid=False,
                    reason="unknown_action",
                )
            )
            break

        valid, reason = validator(action, working, world)
        results.append(
            ActionResult(
                type=action.type,
                args=action.args,
                valid=valid,
                reason=reason,
            )
        )
        if not valid:
            break

        _check_win_loss(working, world)
        if working.state.status != "playing":
            break

    return working, results


def check_invariants(session: SessionState, world: WorldData) -> list[str]:
    """Return a list of rule-invariant violations for the given session state."""
    violations: list[str] = []
    state = session.state

    if state.room not in world.rooms:
        violations.append(f"Invalid room: {state.room}")
    if not (MIN_HEALTH <= state.health <= MAX_HEALTH):
        violations.append(f"Health out of bounds: {state.health}")
    if state.coins < 0:
        violations.append(f"Negative coins: {state.coins}")
    if len(state.inventory) > MAX_INVENTORY:
        violations.append(f"Inventory exceeds {MAX_INVENTORY}: {len(state.inventory)}")
    if state.health == 0 and state.status != "lost":
        violations.append("Health is 0 but status is not 'lost'")

    # Item conservation: every item exists exactly once across rooms, inventory, shop, or consumed
    locations: list[str] = []
    for items_list in session.room_items.values():
        locations.extend(items_list)
    locations.extend(state.inventory)
    locations.extend(session.shop_stock.keys())
    locations.extend(session.consumed_items)

    expected_items = set(world.items.keys())
    actual_items = set(locations)
    if len(locations) != len(expected_items) or actual_items != expected_items:
        violations.append(
            f"Item conservation failed: expected={sorted(expected_items)}, actual={sorted(locations)}"
        )

    for item_id in session.consumed_items:
        if not world.items[item_id].consumable:
            violations.append(f"Non-consumable item was consumed: {item_id}")

    return violations
