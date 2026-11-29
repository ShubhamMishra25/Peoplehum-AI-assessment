# AI Usage Log

## AI Tools Used
- **Antigravity IDE AI Assistant (Gemini / Claude models):** Used for initial project scaffolding, designing and implementing the rule engine, LLM parser/narrator, FastAPI endpoints, and unit tests, plus debugging Ollama thinking-mode latency.

## Example Prompts Used
1. *"DO the project setup first as mentioned in the AI game master md file"* — scaffolded `.gitignore`, `.env.example`, `Makefile`, FastAPI health endpoint, and docs.
2. *"From this point give me a proper implementation plan breakdown the task into small sections"* — produced the 7-phase implementation plan prioritizing the deterministic rule engine before the UI.
3. *"Start with the phase 1 Rule engine"* — implemented `models.py`, `world.py`, `engine.py`, `state_store.py`, and 14 unit tests including a 61-turn sample-session replay.
4. *"Start phase 2"* / *"yes start phase 3"* — built the OpenAI-compatible `LLMClient`, `MOCK_LLM=1` fallback, structured parser with retry, grounded narrator, JSONL turn logger, and API endpoints.

## Times the AI / Model Output Was Wrong & How It Was Caught
1. **Assumed `/no_think` disabled Qwen3 thinking on Ollama (caught by live test & timeout):**
   - **What happened:** Initial `LLMClient` relied on `/no_think` in the system prompt with `max_tokens=300`. Running the live smoke test against `qwen3:1.7b` timed out after `25s` because Ollama still generated reasoning tokens in `message.reasoning`, exhausting `max_tokens` and triggering a retry timeout.
   - **How it was caught & fixed:** Ran a direct comparison script testing `/no_think`, `"think": false`, and `"reasoning_effort": "none"` against `http://localhost:11434/v1/chat/completions`. Added `"reasoning_effort": "none"` with automatic `400`/`422` fallback in `llm_client.py`.
2. **Narrator hallucinated room furniture and used third person (caught by live smoke test):**
   - **What happened:** On `"take the oil lamp and go up"`, `qwen3:1.7b` narrated *"The oil lamp is taken from the counter... The player moves upward"*, inventing a counter in the cellar.
   - **How it was caught & fixed:** Inspected the smoke-test narration output and updated `narrator.py` to require second person (`"You..."`) and explicitly forbid inventing furniture or details not in the validated outcomes.
3. **Mock parser `talk` phrasing assertion mismatch (caught by unit test):**
   - **What happened:** `mock_parse("ask Marlo what he sells")` produced `message="what he sells"` while the sample session had `"what do you sell"`.
   - **How it was caught & fixed:** Caught by `test_mock_mode_replays_all_sample_sessions`; relaxed `talk` message comparison to check `type == "talk"`, `npc`, and non-empty `message`.
4. **Live-play narrator hallucinations and vague `look` targets (caught by playing the UI + reading `logs/turns.jsonl`):**
   - **What happened:** During live testing with `qwen3:1.7b`, asking `"who do i see"` caused the narrator to invent `"a figure standing near the hearth"`, `"take the oil lamp and go up"` narrated moving `"north"` instead of `"up"`, and `"what do you see"` parsed as `look(target="nothing")` (rejected as `target_not_found`).
   - **How it was caught & fixed:** Inspected raw parser/narrator logs in `logs/turns.jsonl`. Added explicit `Room Facts` (`NPCs present: none`, items, exits) and `move(direction)` outcomes to `narrator.py`, plus vague-target normalization (`"nothing"` → `{}`) and move rules in `parser.py`.

## Hours Spent
- **~8.0 hours** across initial setup, rule engine, LLM parser/narrator, FastAPI endpoints, eval runner + live `qwen3:1.7b` run, web UI, hardening, and documentation.
