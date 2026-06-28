# AI Phone Scam Simulator

[日本語](README.md)

> ⚠️ **This software is for crime-prevention education only. Use for actual fraud is strictly prohibited.**

An interactive safety-education game where a local LLM plays the role of a phone scammer. Experience real scam tactics and train yourself to spot them.

## Features

- **8 scam scenarios**: Family impersonation, refund fraud, fictitious billing, police impersonation, tech support fraud, fake delivery, romance scam, SNS investment fraud (easy → hard)
- **Real-time AI dialogue**: Local inference via Ollama + qwen2.5:14b with token streaming
- **Emotion-tagged TTS**: The LLM emits `[calm]` `[urgent]` `[angry]` `[pleading]` tags; VOICEVOX speaker style switches in real time
- **Scenario-specific voices**: Each scam type uses a dedicated VOICEVOX character
- **Sentence-level streaming**: TTS is synthesized and played per sentence, in parallel with LLM generation
- **Voice input**: Microphone input via Web Speech API (optional)
- **Fully local**: No internet connection or external servers required

## Notes

- **Response time**: The local LLM (qwen2.5:14b) may take several seconds to tens of seconds to respond, depending on your PC's specs. A dedicated GPU significantly improves speed, but CPU-only operation is supported.
- **Voice call experience**: Combining this simulator with an AI avatar tool such as [Amical](https://amical.ai/) enables a more realistic voice-call-like interaction.

## Setup

### Requirements

- Python 3.11+
- [Ollama](https://ollama.com/)
- [VOICEVOX](https://voicevox.hiroshiba.jp/) (optional, for TTS)

### Installation

```bash
# Install Python dependencies
make install

# Download the LLM model (~15 GB)
make ollama

# Check VOICEVOX status (optional)
make voicevox
```

> **Note**: `qwen2.5:14b-instruct-q8_0` is ~15 GB. To use the lighter `qwen2.5:7b` (~4 GB), change `DEFAULT_MODEL` in `scripts/llm.py`.

### Start

```bash
make run
```

Your browser will open automatically. If not, visit http://localhost:8765.

## How to Play

1. Click a scenario card to start
2. Receive the scammer's opening call (voice + live subtitles)
3. Respond via text input or the microphone button
4. See your result — did you catch the scammer or get fooled?

## Tech Stack

| Role | Technology |
|------|-----------|
| Local LLM | Ollama + qwen2.5:14b-instruct-q8_0 |
| TTS | VOICEVOX (emotion styles + per-scenario voices) |
| Backend | Python / FastAPI / WebSocket |
| Frontend | HTML / CSS / JS (vanilla, no build step) |
| Audio playback | Web Audio API (`decodeAudioData` + sub-sonic keep-alive) |

## Adding Scenarios

Drop a JSON file into `scripts/scenarios/` and it will be picked up automatically.

### Minimal structure

```json
{
  "id": "my_scenario",
  "name": "シナリオ名",
  "description": "One-line description",
  "difficulty": "easy",
  "scammer_name": "Scammer display name",
  "opening_line": "Opening line (Japanese)",
  "opening_emotion": "calm",
  "required_checkpoints": 2,
  "checkpoints": [
    { "id": "cp1", "label": "Red flag label", "trigger_keywords": ["keyword1", "keyword2"] }
  ],
  "phases": { "hook": {}, "build": {}, "demand": { "amount": 100000 }, "close": {} },
  "system_prompt_extra": "Scammer persona description in Japanese",
  "hangup_lines": ["Line when scammer hangs up"],
  "success_outcome": { "label": "Scam victim", "fake_loss": 100000, "explanation": "Explanation text" },
  "defeat_explanation": "Explanation shown when player wins"
}
```

### Optional features

- **`vars`**: Named substitutions that replace real company/organisation names with fictional ones. Use `{var_name}` anywhere in the JSON.
- **`personas`**: Array of character variants chosen randomly each session (e.g. son / daughter / grandchild). Each entry can override `vars` and top-level fields like `opening_line`.
- **Voice**: Add `"id": { "calm": speaker_id, ... }` to `SCENARIO_VOICES` in `scripts/tts.py` for a scenario-specific VOICEVOX voice.

### Language note

> **Scenario content (names, descriptions, dialogue, checkpoint labels) is Japanese-only.**  
> The UI chrome (buttons, navigation) supports JP/EN toggle, but scenario text is intentionally kept in Japanese. No English translation is required when adding new scenarios.

## File Structure

```
ai-oreore-simulator/
├── scripts/
│   ├── main.py          # FastAPI server & WebSocket handler
│   ├── game.py          # Game engine, state machine, emotion tag parser
│   ├── llm.py           # Ollama streaming client
│   ├── tts.py           # VOICEVOX client (emotion & scenario config)
│   └── scenarios/       # Scenario definitions (JSON)
└── web/
    ├── index.html       # Main UI
    ├── style.css
    └── app.js           # WebSocket, Web Audio API, JP/EN toggle
```

---

*Made with [Claude Code](https://claude.ai/code) (Claude Sonnet 4.6)*
