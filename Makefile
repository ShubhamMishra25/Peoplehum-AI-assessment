.PHONY: setup run test eval

ifeq ($(OS),Windows_NT)
VENV_PYTHON := backend\.venv\Scripts\python.exe
PYTHON := $(if $(wildcard backend/.venv/Scripts/python.exe),$(VENV_PYTHON),python)
CREATE_VENV := python -m venv backend\.venv
else
VENV_PYTHON := backend/.venv/bin/python
SYS_PYTHON := $(shell command -v python3 2>/dev/null || command -v python 2>/dev/null || echo python3)
PYTHON := $(if $(wildcard $(VENV_PYTHON)),$(VENV_PYTHON),$(SYS_PYTHON))
CREATE_VENV := $(SYS_PYTHON) -m venv backend/.venv
endif

setup:
	$(CREATE_VENV)
	$(VENV_PYTHON) -m pip install -r backend/requirements.txt

run:
	$(PYTHON) -c "import os, uvicorn; uvicorn.run('backend.app.main:app', host='0.0.0.0', port=int(os.getenv('PORT', '8000')))"

test:
	$(PYTHON) -c "import os, sys, pytest; os.environ['MOCK_LLM']='1'; sys.exit(pytest.main(['backend/tests', '-v']))"

eval:
	$(PYTHON) -m eval.run_eval
