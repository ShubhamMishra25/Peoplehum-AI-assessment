# Architecture & Design Decisions

Log 5–10 key decisions here as the project progresses (choice, alternatives considered, and rationale).

## 1. Backend stack: Python + FastAPI
- **Choice:** Python 3.11 with FastAPI, Pydantic, PyYAML, and `httpx`.
- **Alternatives:** Node/TypeScript (Express/Fastify).
- **Why:** Strong schema validation with Pydantic, clean YAML parsing, and straightforward HTTP calls to OpenAI-compatible endpoints without heavy agent-framework overhead.

## 2. Turn architecture: Parser → Rule Engine → Narrator
- **Choice:** Strict 3-stage pipeline: Model Call 1 (`parser.py`) → deterministic Python rule engine (`engine.py`) → Model Call 2 (`narrator.py`).
- **Alternatives:** Single combined prompt, or tool-calling loop where the model mutates state directly.
- **Why:** Keeps model calls at ≤ 2 per turn (NFR-2), lets the entire rule engine be unit-tested with `MOCK_LLM=1`, and guarantees the narrator only describes validated outcomes that actually happened.

## 3. Handling Qwen3 thinking mode (`reasoning_effort: "none"` + strip fallback)
- **Choice:** Send `"reasoning_effort": "none"` in `LLMClient.chat()`, automatically fall back (once per client instance) if an OpenAI-compatible server returns `400`/`422`, and still run `strip_thinking()` to strip any `<think>...</think>` tags.
- **Alternatives:** Relying only on `/no_think` in the system prompt, or sending Ollama-only `"think": false`.
- **Why:** Empirically testing `qwen3:1.7b` on Ollama's `/v1/chat/completions` showed `/no_think` and `"think": false` were ignored (still emitting 70–300 reasoning tokens and hitting our 25s timeout), whereas `"reasoning_effort": "none"` disabled reasoning cleanly and cut simple call latency from `6.17s` to `2.47s`. The `400`/`422` fallback preserves portability to other OpenAI-compatible servers (llama.cpp, vLLM).

## 4. Parser prompting, compact context, and invalid-JSON recovery
- **Choice:** Send a compact state summary (current room, exits with lock status, items in room, inventory, NPC/stock if present, and last 2 turn summaries) with player input isolated in the `user` role. Validate output with Pydantic, normalize display-name aliases to `world.yaml` IDs, retry **once** on invalid JSON with the validation error, and fall back to a clarification question if the retry still fails.
- **Alternatives:** Sending full conversation history every turn, or failing the request with HTTP 500 on bad JSON.
- **Why:** Keeps prompt length flat over 60-turn sessions (FR-14 / NFR-3), defends against prompt injection (FR-10), and prevents app crashes on imperfect small-model JSON.

## 5. Truthful narration & shopkeeper dialogue
- **Choice:** Pass only post-validation `ActionResult` records and post-turn `SessionState` to `narrator.py` (with Marlo's personality and firm prices added only when `talk` or `trade` occurs in the shop).
- **Alternatives:** Adding a third LLM call dedicated solely to NPC dialogue.
- **Why:** Stays within the 2-call-per-turn latency budget while keeping Marlo in character and preventing him from inventing discounts or contradicting trade rules.

## 6. Atomic JSON session persistence & strict API error contract
- **Choice:** Store full `SessionState` (including `room_items`, `shop_stock`, `unlocked_exits`, and `consumed_items`) per `session_id` in `data/sessions/{session_id}.json` via atomic temp-file replacement, saved **only after** both parser and narrator succeed. Custom FastAPI exception handlers convert validation/value errors to `400 {"error": "..."}`.
- **Alternatives:** SQLite database, or FastAPI's default `422` validation response.
- **Why:** JSON files are easy to inspect and survive restarts with zero schema migrations; deferring `store.save()` until after narration guarantees a `503` LLM timeout never leaves state half-changed; custom handlers match Section 8's `400`/`404`/`503` `{"error": "..."}` contract.

## 7. Data-driven placeholder world (`world.yaml` & `RULES.md`)
- **Choice:** Built a complete 8-room, 12-item, 2-lock, 1-shopkeeper world in `world.yaml` and `RULES.md` matching Section 5 of the brief while waiting for the candidate starter kit, with `engine.py` loading all rooms, items, prices, and win conditions from `world.yaml` at startup.
- **Alternatives:** Hard-coding rooms/items or blocking implementation until the email reply arrived.
- **Why:** Satisfies FR-1 and lets us build and test every rule end-to-end; swapping in another `world.yaml` requires no code changes beyond any custom item-interaction rules.

## 8. Grounded room facts & input sanitization
- **Choice:** Pass explicit `Room Facts` (`NPCs present: none`, visible items, exits with lock status) and `move(direction)` outcomes to `narrator.py`, sanitize/cap player input (`500` chars in parser, `300` chars single-line in narrator), and short-circuit empty inputs before calling the LLM.
- **Alternatives:** Passing only action results to the narrator and letting it infer room contents, or forwarding raw multi-kilobyte inputs to the LLM.
- **Why:** Live testing with `qwen3:1.7b` showed the narrator hallucinated figures and furniture when room facts were omitted; grounding and sanitization eliminated hallucinations and waste on empty/noisy inputs.
