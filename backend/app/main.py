from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.app.config import Settings, get_settings
from backend.app.engine import apply_turn
from backend.app.llm_client import LLMClient, LLMUnavailableError
from backend.app.logger import TurnLogger
from backend.app.models import (
    ActionResult,
    NewGameRequest,
    NewGameResponse,
    SessionState,
    TurnRequest,
    TurnResponse,
)
from backend.app.narrator import narrate_turn
from backend.app.parser import parse_player_input
from backend.app.state_store import SessionStore
from backend.app.world import WorldData, load_world

ROOT_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT_DIR / "frontend"


class SaveGameRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    save_id: str | None = None


class RuntimeServices:
    """Container for runtime dependencies resolved from Settings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        world_path = Path(settings.world_path)
        if not world_path.is_absolute():
            world_path = ROOT_DIR / world_path
        state_dir = Path(settings.state_dir)
        if not state_dir.is_absolute():
            state_dir = ROOT_DIR / state_dir
        log_file = Path(settings.log_file)
        if not log_file.is_absolute():
            log_file = ROOT_DIR / log_file

        self.world: WorldData = load_world(world_path)
        self.store = SessionStore(state_dir)
        self.logger = TurnLogger(log_file)
        self.llm: LLMClient | None = (
            None
            if settings.mock_llm
            else LLMClient(
                base_url=settings.llm_base_url,
                model=settings.llm_model,
                api_key=settings.llm_api_key,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(title="AI Game Master", version="0.2.0")
    if settings is not None:
        application.state.services = RuntimeServices(settings)

    def _services() -> RuntimeServices:
        if not hasattr(application.state, "services"):
            application.state.services = RuntimeServices(get_settings())
        return application.state.services

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"error": f"Invalid request: {exc.errors()}"})

    @application.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    @application.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})

    @application.get("/api/health")
    def health() -> dict[str, bool]:
        """Readiness check required by the evaluation harness."""
        return {"ok": True}

    @application.post("/api/new", response_model=NewGameResponse)
    def new_game(req: NewGameRequest) -> NewGameResponse:
        svc = _services()
        session = svc.store.create(req.session_id, svc.world)
        return NewGameResponse(state=session.state)

    @application.post("/api/turn", response_model=TurnResponse)
    def play_turn(req: TurnRequest) -> TurnResponse:
        svc = _services()
        turn_start = time.perf_counter()

        session = svc.store.get(req.session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Unknown session_id: {req.session_id}")

        if session.state.status != "playing":
            closing = (
                "The game is already over — you lit the beacon and won! Start a new game to play again."
                if session.state.status == "won"
                else "The game is already over — your adventure has ended. Start a new game to try again."
            )
            return TurnResponse(
                narration=closing,
                actions=[],
                needs_clarification=False,
                state=session.state,
            )

        try:
            parsed = parse_player_input(
                req.input,
                session,
                svc.world,
                llm=svc.llm,
                mock_llm=svc.settings.mock_llm,
            )
        except LLMUnavailableError as exc:
            svc.logger.log_turn(
                {
                    "session_id": req.session_id,
                    "input": req.input,
                    "error": f"parser_unavailable: {exc}",
                    "timings_ms": {"total_ms": round((time.perf_counter() - turn_start) * 1000.0, 2)},
                }
            )
            raise HTTPException(status_code=503, detail="Storyteller model is unavailable or timed out.") from exc

        if parsed.needs_clarification:
            question = parsed.question or "Could you clarify what you want to do?"
            total_ms = (time.perf_counter() - turn_start) * 1000.0
            svc.logger.log_turn(
                {
                    "session_id": req.session_id,
                    "input": req.input,
                    "parser_raw_output": parsed.raw_output,
                    "parsed_actions": [],
                    "needs_clarification": True,
                    "validation_results": [],
                    "narrator_raw_output": question,
                    "narration": question,
                    "timings_ms": {
                        "parser_ms": round(parsed.model_ms, 2),
                        "engine_ms": 0.0,
                        "narrator_ms": 0.0,
                        "total_ms": round(total_ms, 2),
                    },
                    "prompt_chars": parsed.prompt_chars,
                    "state_after": session.state.model_dump(),
                }
            )
            return TurnResponse(
                narration=question,
                actions=[],
                needs_clarification=True,
                state=session.state,
            )

        engine_start = time.perf_counter()
        updated_session, results = apply_turn(parsed.actions, session, svc.world)
        engine_ms = (time.perf_counter() - engine_start) * 1000.0

        try:
            nar_result = narrate_turn(
                req.input,
                results,
                updated_session,
                svc.world,
                llm=svc.llm,
                mock_llm=svc.settings.mock_llm,
            )
        except LLMUnavailableError as exc:
            svc.logger.log_turn(
                {
                    "session_id": req.session_id,
                    "input": req.input,
                    "parser_raw_output": parsed.raw_output,
                    "parsed_actions": [a.model_dump() for a in parsed.actions],
                    "validation_results": [r.model_dump() for r in results],
                    "error": f"narrator_unavailable: {exc}",
                    "timings_ms": {
                        "parser_ms": round(parsed.model_ms, 2),
                        "engine_ms": round(engine_ms, 2),
                        "total_ms": round((time.perf_counter() - turn_start) * 1000.0, 2),
                    },
                }
            )
            raise HTTPException(status_code=503, detail="Storyteller model is unavailable or timed out.") from exc

        summary = ", ".join(
            f"{r.type}({'ok' if r.valid else r.reason})" for r in results
        ) or "no_action"
        updated_session.history.append({"input": req.input[:120], "summary": summary})
        updated_session.history = updated_session.history[-10:]
        svc.store.save(updated_session)

        total_ms = (time.perf_counter() - turn_start) * 1000.0
        svc.logger.log_turn(
            {
                "session_id": req.session_id,
                "input": req.input,
                "parser_raw_output": parsed.raw_output,
                "parsed_actions": [a.model_dump() for a in parsed.actions],
                "needs_clarification": False,
                "validation_results": [r.model_dump() for r in results],
                "narrator_raw_output": nar_result.raw_output,
                "narration": nar_result.narration,
                "timings_ms": {
                    "parser_ms": round(parsed.model_ms, 2),
                    "engine_ms": round(engine_ms, 2),
                    "narrator_ms": round(nar_result.model_ms, 2),
                    "total_ms": round(total_ms, 2),
                },
                "prompt_chars": parsed.prompt_chars,
                "state_after": updated_session.state.model_dump(),
            }
        )

        return TurnResponse(
            narration=nar_result.narration,
            actions=results,
            needs_clarification=False,
            state=updated_session.state,
        )

    @application.get("/api/sessions")
    def list_sessions() -> dict[str, list[dict[str, Any]]]:
        svc = _services()
        summaries: list[dict[str, Any]] = []
        for sid in svc.store.list_sessions():
            sess = svc.store.get(sid)
            if sess is None:
                continue
            room = svc.world.rooms.get(sess.state.room)
            summaries.append(
                {
                    "session_id": sid,
                    "room": sess.state.room,
                    "room_name": room.name if room else sess.state.room,
                    "health": sess.state.health,
                    "coins": sess.state.coins,
                    "inventory_count": len(sess.state.inventory),
                    "status": sess.state.status,
                }
            )
        return {"sessions": summaries}

    @application.get("/api/session/{session_id}")
    def get_session_detail(session_id: str) -> dict[str, Any]:
        svc = _services()
        session = svc.store.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Unknown session_id: {session_id}")
        return _build_ui_session_view(session, svc.world)

    @application.post("/api/save")
    def save_session(req: SaveGameRequest) -> dict[str, Any]:
        svc = _services()
        session = svc.store.get(req.session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Unknown session_id: {req.session_id}")

        target_id = req.save_id.strip() if req.save_id and req.save_id.strip() else req.session_id
        snapshot = session.model_copy(deep=True)
        snapshot.session_id = target_id
        svc.store.save(snapshot)
        return {"ok": True, "session_id": target_id, "state": snapshot.state.model_dump()}

    @application.get("/api/session/{session_id}/logs")
    def get_session_logs(session_id: str) -> dict[str, list[dict[str, Any]]]:
        svc = _services()
        return {"logs": svc.logger.read_session_logs(session_id)}

    @application.get("/")
    def index() -> FileResponse:
        """Serve the web UI entrypoint."""
        return FileResponse(FRONTEND_DIR / "index.html")

    if FRONTEND_DIR.exists():
        application.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    return application


def _build_ui_session_view(session: SessionState, world: WorldData) -> dict[str, Any]:
    room = world.rooms[session.state.room]
    unlocked = set(session.unlocked_exits.get(room.id, []))
    exits = [
        {
            "direction": d,
            "room_id": dest,
            "room_name": world.rooms[dest].name,
            "locked": d in room.locked and d not in unlocked,
        }
        for d, dest in room.exits.items()
    ]
    inventory_details = [
        {"id": iid, "name": world.items[iid].name, "value": world.items[iid].value}
        for iid in session.state.inventory
        if iid in world.items
    ]
    room_item_details = [
        {"id": iid, "name": world.items[iid].name}
        for iid in session.room_items.get(room.id, [])
        if iid in world.items
    ]
    shop_info = None
    if session.state.room == world.shopkeeper.room:
        shop_info = {
            "id": world.shopkeeper.id,
            "name": world.shopkeeper.name,
            "stock": [
                {"id": iid, "name": world.items[iid].name, "price": price}
                for iid, price in session.shop_stock.items()
                if iid in world.items
            ],
        }

    return {
        "session_id": session.session_id,
        "state": session.state.model_dump(),
        "room_name": room.name,
        "room_description": room.description.strip(),
        "exits": exits,
        "room_items": room_item_details,
        "inventory_details": inventory_details,
        "shopkeeper": shop_info,
    }


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=cfg.port, reload=True)
