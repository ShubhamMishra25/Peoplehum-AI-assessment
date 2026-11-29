from __future__ import annotations

import re
from backend.app.models import ActionInput, ActionResult, SessionState
from backend.app.world import WorldData

_DIRECTION_ALIASES = {
    "n": "north",
    "north": "north",
    "s": "south",
    "south": "south",
    "e": "east",
    "east": "east",
    "w": "west",
    "west": "west",
    "u": "up",
    "up": "up",
    "upstairs": "up",
    "d": "down",
    "down": "down",
    "downstairs": "down",
}

_AMBIGUOUS_PRONOUNS = frozenset({"it", "that", "this", "them", "one"})
_CLAUSE_SPLIT_RE = re.compile(r"\s*(?:,?\s+\band\b\s+|,\s*then\s+|;\s*|\bthen\b\s+)", re.IGNORECASE)


def _clean_phrase(text: str) -> str:
    text = re.sub(r"^(?:the|a|an|some|my)\s+", "", text.strip().lower())
    return re.sub(r"[.!?]+$", "", text).strip()


def _match_item(
    phrase: str,
    world: WorldData,
    candidate_ids: list[str] | None = None,
) -> tuple[str | None, list[str]]:
    """Match a user phrase against item IDs/names. Returns (exact_id, ambiguous_matches)."""
    cleaned = _clean_phrase(phrase)
    if not cleaned:
        return None, []
    if cleaned in _AMBIGUOUS_PRONOUNS:
        return None, ["__pronoun__"]

    underscored = cleaned.replace(" ", "_")
    if underscored in world.items:
        return underscored, []

    pool = candidate_ids if candidate_ids is not None else list(world.items.keys())
    exact = []
    partial = []
    for item_id in pool:
        item = world.items.get(item_id)
        if not item:
            continue
        name = item.name.lower()
        if cleaned == name or cleaned == item_id.lower():
            exact.append(item_id)
        elif cleaned in name or cleaned in item_id.lower().replace("_", " "):
            partial.append(item_id)

    if len(exact) == 1:
        return exact[0], []
    if len(partial) == 1:
        return partial[0], []
    if len(partial) > 1:
        return None, partial

    # Fallback against all world items if not found in candidate pool
    if candidate_ids is not None:
        return _match_item(phrase, world, candidate_ids=None)
    return None, []


def _match_npc(phrase: str, world: WorldData) -> str | None:
    cleaned = _clean_phrase(phrase)
    sk_id = world.shopkeeper.id.lower()
    sk_name = world.shopkeeper.name.lower()
    if cleaned in {sk_id, sk_name, "shopkeeper", "merchant", "him", "her"}:
        return world.shopkeeper.id
    return cleaned or None


def mock_parse(
    player_input: str, session: SessionState, world: WorldData
) -> tuple[list[ActionInput], bool, str | None]:
    """Rule-based parser for MOCK_LLM=1 mode supporting multi-action and clarification."""
    raw = player_input.strip()
    if not raw:
        return [], True, "What would you like to do?"

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(raw) if c.strip()]
    actions: list[ActionInput] = []

    room_items = session.room_items.get(session.state.room, [])
    inv_items = session.state.inventory
    stock_items = list(session.shop_stock.keys())

    for clause in clauses:
        low = clause.lower().strip().rstrip(".!?")

        if low in {"inventory", "inv", "i", "bag"} or "carrying" in low or "what do i have" in low:
            actions.append(ActionInput(type="inventory", args={}))
            continue

        if low in {"look", "look around", "l", "observe", "describe room"}:
            actions.append(ActionInput(type="look", args={}))
            continue

        m = re.match(r"^(?:look at|examine|inspect|read|check)\s+(.+)$", low)
        if m:
            target_phrase = m.group(1)
            item_id, amb = _match_item(target_phrase, world, room_items + inv_items)
            if amb:
                names = ", ".join(world.items[i].name for i in amb if i in world.items)
                return [], True, (f"Which one do you mean: {names}?" if names else "What do you want to look at?")
            if item_id:
                actions.append(ActionInput(type="look", args={"target": item_id}))
            else:
                npc = _match_npc(target_phrase, world)
                actions.append(ActionInput(type="look", args={"target": npc or _clean_phrase(target_phrase)}))
            continue

        if low in _DIRECTION_ALIASES:
            actions.append(ActionInput(type="move", args={"direction": _DIRECTION_ALIASES[low]}))
            continue

        m = re.match(r"^(?:go|move|walk|head|climb|enter|travel|step)\s+(?:to\s+|into\s+|towards\s+)?(.+)$", low)
        if m:
            dest = _clean_phrase(m.group(1))
            if dest in _DIRECTION_ALIASES:
                actions.append(ActionInput(type="move", args={"direction": _DIRECTION_ALIASES[dest]}))
            else:
                actions.append(ActionInput(type="move", args={"room": dest}))
            continue

        m = re.match(r"^(?:take|grab|pick up|get|collect|steal)\s+(.+)$", low)
        if m:
            item_id, amb = _match_item(m.group(1), world, room_items)
            if amb:
                if amb == ["__pronoun__"]:
                    return [], True, "What item would you like to take?"
                names = " or ".join(world.items[i].name for i in amb if i in world.items)
                return [], True, f"Which one do you want to take: {names}?"
            actions.append(ActionInput(type="take", args={"item": item_id or _clean_phrase(m.group(1))}))
            continue

        m = re.match(r"^(?:drop|leave|put down|discard)\s+(.+)$", low)
        if m:
            item_id, amb = _match_item(m.group(1), world, inv_items)
            if amb:
                return [], True, "Which item would you like to drop?"
            actions.append(ActionInput(type="drop", args={"item": item_id or _clean_phrase(m.group(1))}))
            continue

        m = re.match(r"^(?:eat|consume|drink)\s+(.+)$", low)
        if m:
            item_id, _ = _match_item(m.group(1), world, inv_items)
            actions.append(ActionInput(type="use", args={"item": item_id or _clean_phrase(m.group(1))}))
            continue

        m = re.match(r"^(?:use|apply|light|fill|unlock)\s+(.+?)\s+(?:on|with|to)\s+(.+)$", low)
        if m:
            p1, p2 = m.group(1), m.group(2)
            # Handle "unlock door with iron key" vs "use iron key on door"
            if low.startswith("unlock "):
                item_id, _ = _match_item(p2, world, inv_items)
                target = _clean_phrase(p1)
            else:
                item_id, _ = _match_item(p1, world, inv_items)
                t_item, _ = _match_item(p2, world, room_items)
                target = t_item or _clean_phrase(p2)
            actions.append(ActionInput(type="use", args={"item": item_id or _clean_phrase(p1), "target": target}))
            continue

        m = re.match(r"^use\s+(.+)$", low)
        if m:
            item_id, amb = _match_item(m.group(1), world, inv_items)
            if amb:
                return [], True, "Which item would you like to use?"
            actions.append(ActionInput(type="use", args={"item": item_id or _clean_phrase(m.group(1))}))
            continue

        m = re.match(r"^(?:buy|purchase)\s+(.+)$", low)
        if m:
            item_id, amb = _match_item(m.group(1), world, stock_items)
            if amb:
                return [], True, "Which item would you like to buy?"
            actions.append(
                ActionInput(
                    type="trade",
                    args={"npc": world.shopkeeper.id, "item": item_id or _clean_phrase(m.group(1)), "mode": "buy"},
                )
            )
            continue

        m = re.match(r"^(?:sell)\s+(.+)$", low)
        if m:
            item_id, amb = _match_item(m.group(1), world, inv_items)
            if amb:
                return [], True, "Which item would you like to sell?"
            actions.append(
                ActionInput(
                    type="trade",
                    args={"npc": world.shopkeeper.id, "item": item_id or _clean_phrase(m.group(1)), "mode": "sell"},
                )
            )
            continue

        m = re.match(r"^(?:talk|speak|chat)\s+(?:to|with)\s+([a-z0-9_ ]+?)(?:\s+about\s+(.+))?$", low)
        if m:
            npc = _match_npc(m.group(1), world) or world.shopkeeper.id
            msg = m.group(2) or "hello"
            actions.append(ActionInput(type="talk", args={"npc": npc, "message": msg}))
            continue

        m = re.match(r"^ask\s+([a-z0-9_]+)\s+(.+)$", low)
        if m:
            npc = _match_npc(m.group(1), world) or world.shopkeeper.id
            actions.append(ActionInput(type="talk", args={"npc": npc, "message": m.group(2)}))
            continue

        if "discount" in low or "haggle" in low or "marlo" in low:
            actions.append(ActionInput(type="talk", args={"npc": world.shopkeeper.id, "message": clause}))
            continue

        # Fallback: unrecognized clause becomes empty actions
        return [], False, None

    return actions, False, None


_REJECTION_MESSAGES = {
    "no_exit": "There is no path in that direction.",
    "exit_locked": "The way is locked fast and won't budge.",
    "not_an_item": "You don't see anything like that you can pick up.",
    "item_not_in_room": "That isn't here in this room.",
    "not_portable": "It's far too heavy and fixed in place to carry.",
    "inventory_full": "Your hands and pack are full (5/5 items). Drop or sell something first.",
    "item_not_in_inventory": "You aren't carrying that.",
    "already_unlocked": "That lock is already open.",
    "invalid_target": "That key doesn't fit there.",
    "already_oiled": "The beacon's reservoir is already full of oil.",
    "needs_oil_first": "The wick is dry — you need oil in the beacon before lighting it.",
    "cannot_use": "Nothing happens when you try to use that here.",
    "no_shopkeeper": "There is nobody here to trade with.",
    "npc_not_here": "There is no one by that name here.",
    "not_in_stock": "Marlo checks his shelf and shakes his head — he doesn't have that in stock.",
    "not_enough_coins": "You count your coins and realize you can't afford that.",
    "target_not_found": "You look around, but don't spot that here.",
}


def mock_narrate(
    results: list[ActionResult], session: SessionState, world: WorldData
) -> str:
    """Canned, state-truthful narration for MOCK_LLM=1 mode."""
    if not results:
        room = world.rooms[session.state.room]
        return f"You pause in the {room.name}, unsure how to proceed."

    parts: list[str] = []
    room = world.rooms[session.state.room]

    for res in results:
        if not res.valid:
            parts.append(_REJECTION_MESSAGES.get(res.reason or "", "You can't do that right now."))
            break

        if res.type == "move":
            desc = room.description.strip()
            msg = f"You move into the {room.name}. {desc}"
            if room.on_enter_damage > 0 and room.on_enter_message:
                msg += f" {room.on_enter_message}"
            parts.append(msg)
        elif res.type == "take":
            item_name = world.items[res.args["item"]].name
            parts.append(f"You pick up the {item_name}.")
        elif res.type == "drop":
            item_name = world.items[res.args["item"]].name
            parts.append(f"You set down the {item_name}.")
        elif res.type == "use":
            item_id = res.args["item"]
            item_def = world.items[item_id]
            if item_def.use_message:
                parts.append(item_def.use_message)
            elif res.args.get("target") in {"old_beacon", "beacon"}:
                if item_id == "lantern_oil":
                    parts.append("You pour the thick lantern oil into the brass beacon's reservoir.")
                else:
                    parts.append("You strike a match and touch it to the oiled wick. A bright golden beam flares to life!")
            else:
                parts.append(f"You turn the {item_def.name} in the lock — with a heavy click, the way unlocks.")
        elif res.type == "trade":
            item_name = world.items[res.args["item"]].name
            if res.args.get("mode") == "buy":
                parts.append(f"Marlo slides the {item_name} across the counter with a cheerful nod.")
            else:
                parts.append(f"Marlo inspects the {item_name}, weighs it on his brass scale, and hands over the coins.")
        elif res.type == "talk":
            stock_list = ", ".join(
                f"{world.items[k].name} ({v} coins)" for k, v in session.shop_stock.items()
            ) or "nothing right now"
            parts.append(
                f'{world.shopkeeper.name} beams warmly. "Prices are firm, friend! Right now I have: {stock_list}."'
            )
        elif res.type == "look":
            target = res.args.get("target")
            if not target or target in {"around", "room", room.id}:
                items_here = [world.items[i].name for i in session.room_items.get(room.id, [])]
                exits_here = ", ".join(room.exits.keys())
                item_str = f" You see: {', '.join(items_here)}." if items_here else ""
                parts.append(f"{room.name}: {room.description.strip()}{item_str} Exits: {exits_here}.")
            elif target in world.items:
                parts.append(world.items[target].description.strip())
            elif target.lower() in {world.shopkeeper.id.lower(), world.shopkeeper.name.lower()}:
                parts.append(f"{world.shopkeeper.name} stands behind the counter, polishing his brass scale.")
            else:
                parts.append(f"You inspect the {target}.")
        elif res.type == "inventory":
            if session.state.inventory:
                names = ", ".join(world.items[i].name for i in session.state.inventory)
                parts.append(f"You are carrying ({len(session.state.inventory)}/5): {names}.")
            else:
                parts.append("Your pack is empty (0/5).")

    if session.state.status == "won":
        parts.append("The lighthouse beacon blazes across the dark sea — a distant ship sounds its horn in reply. You've won!")
    elif session.state.status == "lost":
        parts.append("Your strength gives out on the cold stone. Game over.")

    return " ".join(parts)
