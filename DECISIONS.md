# Architecture & Design Decisions

Log 5–10 key decisions here as the project progresses (choice, alternatives considered, and rationale).

## 1. Backend stack: Python + FastAPI
- **Choice:** Python 3.11 with FastAPI, Pydantic, PyYAML, and `httpx`.
- **Alternatives:** Node/TypeScript (Express/Fastify).
- **Why:** Strong schema validation with Pydantic, clean YAML parsing, and straightforward async/sync HTTP calls to OpenAI-compatible endpoints.
