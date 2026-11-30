# AI Game Master — The Lighthouse

A natural-language text adventure powered by a deterministic Python rule engine, a FastAPI backend, a lightweight browser UI, and a local OpenAI-compatible LLM (`qwen3:4b` / `qwen3:1.7b` via Ollama, plus `MOCK_LLM=1` mode).

## Quick Start (5 commands or fewer)

### Linux / macOS / Windows (with `make`)
```bash
cp .env.example .env
make setup
make run
```

*(If `backend/requirements.txt` is already installed globally or env vars like `LLM_BASE_URL`/`LLM_MODEL` are injected directly by a container, you can skip `cp`/`make setup` and run `make run` directly. On Windows, install `make` via `scoop install make` or use the PowerShell commands below.)*

### Windows (PowerShell without `make`)
```powershell
Copy-Item .env.example .env
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Then open **http://localhost:8000** in Chrome or Firefox.

### Running Tests & Evals
- **Unit & API tests (no model required, runs with `MOCK_LLM=1`):**
  - `make test` (or `backend\.venv\Scripts\python.exe -m pytest backend\tests -v`)
- **Full evaluation suite (`eval_results.json`):**
  - `make eval` (or `backend\.venv\Scripts\python.exe -m eval.run_eval`)
- **Local Ollama setup:**
  ```bash
  ollama pull qwen3:4b   # or qwen3:1.7b on 8 GB CPU laptops
  ```
  Set `MOCK_LLM=1` in `.env` to play or test the full UI with no local model running.

---

## Architecture Overview

```
Player Input
   │
   ▼
[1] Parser (LLM Call 1 / Mock)   ──► compact state summary + last 2 turns (user role isolated)
   │
   ▼
[2] Schema Check + Normalizer    ──► Pydantic validation, alias -> world.yaml ID, 1 retry on bad JSON
   │
   ▼
[3] Deterministic Rule Engine    ──► enforces exits, locks, 5-item cap, conservation, HP 0-10, trades
   │                                 stops at first invalid action; persists atomically after turn
   ▼
[4] Narrator (LLM Call 2 / Mock) ──► receives ONLY validated ActionResults + Room Facts (never invents state)
   │
   ▼
API Response (/api/turn) + JSONL Turn Log + Web UI (Play / State / Debug Panels)
```

Key design principle: **the model suggests actions and writes prose, while Python code owns 100% of state transitions and rule enforcement.**

---

## Evaluation Findings (`qwen3:1.7b` on Windows CPU)

Evaluated across `eval/sample_sessions.jsonl` (61 turns across 5 sessions), `eval/walkthrough.txt` (29 turns), `eval/long_session.txt` (62 turns), and `eval/edge_cases.jsonl` (6 adversarial cases), recorded in `eval_results.json`:

| Metric | `qwen3:1.7b` (Live) | `MOCK_LLM=1` |
|---|---|---|
| **Rule violations** | **0** | **0** |
| **Action accuracy** | **98.36%** (60 / 61) | **100.0%** (61 / 61) |
| **State match** | **100.0%** (61 / 61) | **100.0%** (61 / 61) |
| **Walkthrough won** | **Yes (`true`)** | **Yes (`true`)** |
| **Edge cases passed** | **6 / 6** | **6 / 6** |
| **Latency (p50 / p90)** | **12.87s / 16.61s** | **0.019s / 0.022s** |
| **60-turn early vs. late avg** | **10.87s vs. 14.07s** | **0.014s vs. 0.017s** |

### Failure Modes Found & Fixed
1. **Qwen3 thinking tokens exhausting `max_tokens` (~100% timeout rate initially):** Ollama's `/v1/chat/completions` ignored `/no_think` and `"think": false`, burning 300 tokens on reasoning before outputting JSON. **Fix:** Send `"reasoning_effort": "none"` (with automatic `400`/`422` fallback for non-Ollama servers) plus `<think>` stripping, cutting call latency to ~5–7s.
2. **Narrator inventing room details & wrong move direction (observed in live play):** When asked `"who do i see"`, the narrator invented a figure near the hearth, and on `"go up"` it narrated moving `"north"`. **Fix:** Added explicit `Room Facts` (`NPCs present: none`, visible items, exits) and exact `move(direction)` in `narrator.py`.
3. **Vague `look` targets (`"what do you see"` → `look(target="nothing")`):** **Fix:** Added a rule/example in `parser.py` and stripped vague targets (`nothing`, `everything`, `exits`, `people`) in `_normalize_actions`.
4. **Remaining parser misses in `eval_results.json`:**
   - `"take Marlo"` (`s4` turn 12, 1/61): `qwen3:1.7b` parsed as `talk(npc="marlo")` instead of `take(item="marlo")` (state still matched 100%, 0 rule violations).
   - `"eat bread"` (in `edge_cases.jsonl`): `qwen3:1.7b` emitted `[]` because `"eat"` wasn't explicitly aliased to `use` in the LLM parser prompt (`MOCK_LLM=1` handles `"eat"`).

---

## Known Limitations
- **Placeholder world:** The candidate starter kit files were not received before implementation, so `world.yaml`, `RULES.md`, `eval/sample_sessions.jsonl`, and `eval/walkthrough.txt` were constructed from Section 5 of the brief. Because the engine loads rooms, items, prices, and win conditions dynamically from `world.yaml`, another kit can be dropped in with minimal changes.
- **Evaluated locally on `qwen3:1.7b` (CPU):** Tested on `qwen3:1.7b` rather than `qwen3:4b` due to local hardware constraints (`p50 = 12.87s` on CPU); the app uses `LLM_MODEL` from env for grading on `qwen3:4b`.
- **Non-streaming responses:** Turns wait for both parser and narrator calls before rendering (UI shows a live elapsed timer while waiting).
- **Verb synonyms:** Unlisted verbs like `"eat"` or `"drink"` can occasionally map to `[]` on small models when not explicitly mentioned in the parser prompt.

---

## Screenshots & Demo Video
- **Demo Video (< 3 min):** https://drive.google.com/file/d/1wcDUeYnjVkmxiwhtTfz-nvaLbd5XoxgE/view?usp=sharing
- **Screenshots:** *(Add 2–3 screenshots of the Play screen, Shopkeeper interaction, and Debug Panel in `docs/screenshots/` and link below before zipping)*
  - Play screen & State panel: `docs/screenshots/play.png` *(placeholder)*
  - Debug trace panel: `docs/screenshots/debug.png` *(placeholder)*
