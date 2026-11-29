# AI Game Master

Text adventure engine powered by a deterministic rule engine and a local OpenAI-compatible LLM (`qwen3:4b` via Ollama).

## Quick Start (5 commands or fewer)

### Linux / macOS / Git Bash (with `make`)
```bash
cp .env.example .env
make setup
make run
```

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Then open http://localhost:8000 in your browser.

## Tests & Evals
- Run unit tests (no model required): `make test` (or `backend\.venv\Scripts\python.exe -m pytest backend\tests -v`)
- Run evals: `make eval` (or `backend\.venv\Scripts\python.exe -m eval.run_eval`)

## Local Model Setup (Ollama)
```bash
ollama pull qwen3:4b
ollama run qwen3:4b "Describe a damp cellar in one sentence."
```

To run without a local model, set `MOCK_LLM=1` in `.env`.
