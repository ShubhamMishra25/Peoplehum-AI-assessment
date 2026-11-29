from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import yaml


@dataclass(frozen=True)
class RoomDef:
    id: str
    name: str
    description: str
    exits: dict[str, str]
    items: list[str]
    locked: dict[str, str] = field(default_factory=dict)
    on_enter_damage: int = 0
    on_enter_message: str | None = None


@dataclass(frozen=True)
class ItemDef:
    id: str
    name: str
    description: str
    portable: bool
    value: int
    consumable: bool = False
    heal: int = 0
    use_message: str | None = None


@dataclass(frozen=True)
class ShopkeeperDef:
    id: str
    name: str
    room: str
    personality: str
    stock: dict[str, int]
    buys_at: str = "half price, rounded down"


@dataclass(frozen=True)
class WinCondition:
    room: str
    required_flags: tuple[str, ...]


@dataclass(frozen=True)
class StartConfig:
    room: str
    health: int
    coins: int
    inventory: list[str]


@dataclass(frozen=True)
class WorldData:
    start: StartConfig
    rooms: dict[str, RoomDef]
    items: dict[str, ItemDef]
    shopkeeper: ShopkeeperDef
    win: WinCondition


def _parse_required_flags(requires: dict[str, Any]) -> tuple[str, ...]:
    if not requires:
        return ()
    if "flag" in requires and isinstance(requires["flag"], str):
        return (requires["flag"],)
    if "flags" in requires and isinstance(requires["flags"], list):
        return tuple(str(f) for f in requires["flags"])
    return tuple(str(k) for k, v in requires.items() if v)


def load_world(path: str | Path) -> WorldData:
    """Load and validate world configuration from a YAML file."""
    world_path = Path(path)
    if not world_path.exists():
        raise FileNotFoundError(f"World file not found: {world_path}")

    raw = yaml.safe_load(world_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("world.yaml must parse to a mapping")

    for required_key in ("start", "rooms", "items", "shopkeeper", "win"):
        if required_key not in raw:
            raise ValueError(f"world.yaml missing required section: {required_key}")

    start_raw = raw["start"]
    start = StartConfig(
        room=str(start_raw["room"]),
        health=int(start_raw.get("health", 10)),
        coins=int(start_raw.get("coins", 5)),
        inventory=list(start_raw.get("inventory", [])),
    )

    rooms: dict[str, RoomDef] = {}
    for room_id, r in raw["rooms"].items():
        on_enter = r.get("on_enter") or {}
        rooms[room_id] = RoomDef(
            id=room_id,
            name=str(r["name"]),
            description=str(r.get("description", "")),
            exits=dict(r.get("exits") or {}),
            items=list(r.get("items") or []),
            locked=dict(r.get("locked") or {}),
            on_enter_damage=int(on_enter.get("damage", 0)),
            on_enter_message=on_enter.get("message"),
        )

    items: dict[str, ItemDef] = {}
    for item_id, it in raw["items"].items():
        on_use = it.get("on_use") or {}
        items[item_id] = ItemDef(
            id=item_id,
            name=str(it["name"]),
            description=str(it.get("description", "")),
            portable=bool(it.get("portable", True)),
            value=int(it.get("value", 0)),
            consumable=bool(it.get("consumable", False)),
            heal=int(on_use.get("heal", 0)),
            use_message=on_use.get("message"),
        )

    sk_raw = raw["shopkeeper"]
    shopkeeper = ShopkeeperDef(
        id=str(sk_raw["id"]),
        name=str(sk_raw.get("name", sk_raw["id"].title())),
        room=str(sk_raw["room"]),
        personality=str(sk_raw.get("personality", "")),
        stock={str(k): int(v) for k, v in (sk_raw.get("stock") or {}).items()},
        buys_at=str(sk_raw.get("buys_at", "half price, rounded down")),
    )

    win_raw = raw["win"]
    win = WinCondition(
        room=str(win_raw["room"]),
        required_flags=_parse_required_flags(win_raw.get("requires") or {}),
    )

    _validate_world(start, rooms, items, shopkeeper, win)
    return WorldData(
        start=start,
        rooms=rooms,
        items=items,
        shopkeeper=shopkeeper,
        win=win,
    )


def _validate_world(
    start: StartConfig,
    rooms: dict[str, RoomDef],
    items: dict[str, ItemDef],
    shopkeeper: ShopkeeperDef,
    win: WinCondition,
) -> None:
    if start.room not in rooms:
        raise ValueError(f"Start room '{start.room}' does not exist in rooms")
    if shopkeeper.room not in rooms:
        raise ValueError(f"Shopkeeper room '{shopkeeper.room}' does not exist in rooms")
    if win.room not in rooms:
        raise ValueError(f"Win room '{win.room}' does not exist in rooms")

    for room_id, room in rooms.items():
        for direction, dest in room.exits.items():
            if dest not in rooms:
                raise ValueError(f"Room '{room_id}' exit '{direction}' points to unknown room '{dest}'")
        for direction, key_id in room.locked.items():
            if direction not in room.exits:
                raise ValueError(f"Room '{room_id}' locked exit '{direction}' is not in exits")
            if key_id not in items:
                raise ValueError(f"Room '{room_id}' locked exit '{direction}' requires unknown item '{key_id}'")

    seen_items: dict[str, str] = {}
    for item_id in start.inventory:
        if item_id not in items:
            raise ValueError(f"Start inventory has unknown item '{item_id}'")
        if item_id in seen_items:
            raise ValueError(f"Duplicate item placement for '{item_id}'")
        seen_items[item_id] = "start.inventory"

    for room_id, room in rooms.items():
        for item_id in room.items:
            if item_id not in items:
                raise ValueError(f"Room '{room_id}' has unknown item '{item_id}'")
            if item_id in seen_items:
                raise ValueError(f"Item '{item_id}' placed in both '{seen_items[item_id]}' and 'rooms.{room_id}'")
            seen_items[item_id] = f"rooms.{room_id}"

    for item_id in shopkeeper.stock:
        if item_id not in items:
            raise ValueError(f"Shopkeeper stock has unknown item '{item_id}'")
        if item_id in seen_items:
            raise ValueError(f"Item '{item_id}' placed in both '{seen_items[item_id]}' and 'shopkeeper.stock'")
        seen_items[item_id] = "shopkeeper.stock"
