# Product Brief — AI Game Master

## Who the player is
- **Primary user (Player):** Someone who enjoys classic text-adventure exploration and puzzle solving, and wants to type natural English sentences ("take the oil lamp and go up", "ask Marlo for a discount") without memorizing rigid verb-noun parser syntax.
- **Secondary user (Game Developer):** Needs full visibility into how natural language was interpreted, why each action succeeded or was rejected, and whether rules stay intact across long sessions and edge cases.

## What makes the game fun and fair
- **Fun:** Expressive natural-language input, multi-action turns that chain naturally, atmospheric second-person narration grounded in the lighthouse setting, and a cheerful shopkeeper (Marlo) who chats in character.
- **Fair:** Every rule in `RULES.md` is enforced deterministically in Python (`backend/app/engine.py`), never by the LLM. Inventory capacity (`5`), item conservation, health (`0–10`), coin bounds (`>= 0`), locked doors, and firm shop prices hold regardless of what the player types or what the model predicts. When commands are ambiguous (`"take it"`), the game asks rather than guessing wrong; when actions fail, the player receives an in-world explanation instead of raw errors.

## What we built
- **Deterministic rule engine (`engine.py`, `world.py`, `models.py`):** Data-driven loader for `world.yaml` with pure validators for all 8 actions (`move`, `take`, `drop`, `use`, `talk`, `trade`, `look`, `inventory`), sequential multi-action execution stopping at the first invalid step, win/loss detection, and item-conservation invariants.
- **Resilient LLM pipeline (`llm_client.py`, `parser.py`, `narrator.py`, `mock_llm.py`):** OpenAI-compatible client with timeouts, Qwen3 thinking suppression (`reasoning_effort: "none"` + fallback + `<think>` stripping), compact state-summary prompting (flat over 60+ turns), JSON schema validation with 1 automatic retry, `user`-role prompt-injection isolation, grounded narration, and a full `MOCK_LLM=1` mode.
- **FastAPI service & persistence (`main.py`, `state_store.py`, `logger.py`):** Exact `/api/health`, `/api/new`, and `/api/turn` contract plus save/load/debug-log endpoints, atomic JSON session persistence, rollback-safe `503` handling, and JSONL turn telemetry.
- **Web UI (`frontend/`):** Play screen, always-visible State Panel (room, exits, items, `X / 5` inventory, health bar, coins, shop stock), toggleable Debug Trace panel, New/Save/Load controls, clickable intro examples, live thinking timer, clarification/blocked markers, and error retry.
- **Tests & Evals (`backend/tests/`, `eval/`):** 40 unit/integration tests (`MOCK_LLM=1`) and an automated HTTP eval runner producing `eval_results.json`.

## What we cut and why
- **Token-by-token streaming narration (FR-16):** Cut to keep the `/api/turn` JSON contract simple and predictable within the 10-hour budget; mitigated in the UI with a live elapsed-time thinking indicator.
- **`hint` command (FR-17):** Cut in favor of spending time hardening parser accuracy, anti-hallucination narrator grounding, and automated evals.
- **SQLite migrations & custom styling polish:** Kept atomic per-session JSON files and a clean dark theme with zero frontend build tooling so setup stays under 5 commands.

## What we'd do next
1. **Test and tune against `qwen3:4b` and the official starter kit** (adding `"eat"`/`"drink"` verb aliases and `take <npc>` examples to the parser prompt).
2. **Stream narrator tokens** via Server-Sent Events (SSE) on a dedicated UI endpoint while keeping `/api/turn` unchanged for automated grading.
3. **Add a soft-hint system** derived deterministically from unreachable flags/locked doors so stuck players get gentle nudges without spoilers.
