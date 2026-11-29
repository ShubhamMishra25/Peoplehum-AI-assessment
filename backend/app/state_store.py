from __future__ import annotations

import re
from pathlib import Path

from backend.app.engine import create_initial_session
from backend.app.models import SessionState
from backend.app.world import WorldData

_SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class SessionStore:
    """Persists game sessions as JSON files on disk."""

    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def _session_path(self, session_id: str) -> Path:
        if not _SAFE_SESSION_ID.match(session_id):
            raise ValueError("Invalid session_id: use 1-64 alphanumeric, '_' or '-' characters")
        return self.state_dir / f"{session_id}.json"

    def create(self, session_id: str, world: WorldData) -> SessionState:
        session = create_initial_session(session_id, world)
        self.save(session)
        return session

    def get(self, session_id: str) -> SessionState | None:
        path = self._session_path(session_id)
        if not path.exists():
            return None
        return SessionState.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, session: SessionState) -> None:
        path = self._session_path(session.session_id)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(session.model_dump_json(indent=2), encoding="utf-8")
        tmp_path.replace(path)

    def list_sessions(self) -> list[str]:
        return sorted(p.stem for p in self.state_dir.glob("*.json"))
