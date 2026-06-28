.PHONY: install run ollama voicevox clean

PORT ?= 8765
VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

install: $(VENV)/bin/activate
	@echo "Done. Next steps:"
	@echo "  make ollama   - Download the LLM model"
	@echo "  make voicevox - Check VOICEVOX status"
	@echo "  make run      - Start the server"

$(VENV)/bin/activate:
	@echo "Creating virtual environment..."
	python3 -m venv $(VENV)
	@echo "Installing Python dependencies..."
	$(PIP) install --quiet fastapi uvicorn aiohttp

run: $(VENV)/bin/activate
	@echo "Starting AIオレオレ詐欺シミュレーター on http://localhost:$(PORT)"
	cd scripts && ../$(PYTHON) main.py

ollama:
	@which ollama > /dev/null 2>&1 || (echo "Ollama not found. Install: brew install ollama" && exit 1)
	@echo "Pulling qwen2.5:14b-instruct-q8_0 (~15 GB, may take a while)..."
	ollama pull qwen2.5:14b-instruct-q8_0
	# Lighter alternative (faster, lower quality): ollama pull qwen2.5:7b
	@echo "Done."

voicevox:
	@curl -s http://localhost:50021/version > /dev/null 2>&1 \
		&& echo "VOICEVOX is running." \
		|| echo "VOICEVOX is NOT running. Start it from https://voicevox.hiroshiba.jp/"

clean:
	find scripts -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	find scripts -name "*.pyc" -delete 2>/dev/null || true
	rm -rf $(VENV)
	@echo "Cleaned."
