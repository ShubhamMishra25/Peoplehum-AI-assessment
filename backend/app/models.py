from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


ActionType = Literal[
    "move",
    "take",
    "drop",
    "use",
    "talk",
    "trade",
    "look",
    "inventory",
]

GameStatus = Literal["playing", "won", "lost"]


class GameState(BaseModel):
    """Public game state matching the API contract."""

    room: str
    inventory: list[str] = Field(default_factory=list)
    health: int = 10
    coins: int = 5
    flags: dict[str, bool] = Field(default_factory=dict)
    status: GameStatus = "playing"


class SessionState(BaseModel):
    """Full persisted session state including mutable world item locations."""

    session_id: str
    state: GameState
    room_items: dict[str, list[str]] = Field(default_factory=dict)
    shop_stock: dict[str, int] = Field(default_factory=dict)
    unlocked_exits: dict[str, list[str]] = Field(default_factory=dict)
    consumed_items: list[str] = Field(default_factory=list)
    history: list[dict[str, str]] = Field(default_factory=list)


class ActionInput(BaseModel):
    """A single parsed action before validation."""

    type: ActionType
    args: dict[str, Any] = Field(default_factory=dict)


class ActionResult(BaseModel):
    """A single action after rule-engine validation."""

    type: ActionType
    args: dict[str, Any] = Field(default_factory=dict)
    valid: bool
    reason: str | None = None


class NewGameRequest(BaseModel):
    session_id: str = Field(..., min_length=1)


class NewGameResponse(BaseModel):
    state: GameState


class TurnRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    input: str


class TurnResponse(BaseModel):
    narration: str
    actions: list[ActionResult]
    needs_clarification: bool = False
    state: GameState
