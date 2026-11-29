.PHONY: setup run test eval

PYTHON := backend/.venv/bin/python
ifeq ($(OS),Windows_NT)
	PYTHON := backend/.venv/Scripts/python.exe
endif

setup:
	python -m venv backend/.venv || python3 -m venv backend/.venv
	$(PYTHON) -m pip install -r backend/requirements.txt

run:
	$(PYTHON) -m uvicorn backend.app.main:app --host 0.0.0.0 --port $${PORT:-8000}

test:
	MOCK_LLM=1 $(PYTHON) -m pytest backend/tests -v

eval:
	$(PYTHON) -m eval.run_eval
