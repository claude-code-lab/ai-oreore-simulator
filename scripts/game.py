"""Game engine: manages state machine for the scammer AI."""

import json
import random
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

SCENARIOS_DIR = Path(__file__).parent / "scenarios"


class Phase(str, Enum):
    HOOK = "hook"
    BUILD = "build"
    DEMAND = "demand"
    CLOSE = "close"


class GameResult(str, Enum):
    ONGOING = "ongoing"
    PLAYER_WIN = "player_win"      # player saw through it
    SCAMMER_WIN = "scammer_win"    # player fell for it
    SCAMMER_HANGUP = "scammer_hangup"  # scammer chose to end


@dataclass
class GameState:
    scenario_id: str
    trust: int = 50       # scammer's trust in the player
    suspicion: int = 0    # scammer's suspicion of the player
    urgency: int = 20     # scammer's urgency level
    phase: Phase = Phase.HOOK
    turn_count: int = 0
    result: GameResult = GameResult.ONGOING
    history: list[dict] = field(default_factory=list)
    detected_checkpoints: set = field(default_factory=set)


def _apply_vars(obj, vars: dict):
    """Recursively substitute {key} placeholders using scenario vars dict."""
    if isinstance(obj, str):
        return obj.format_map(vars)
    if isinstance(obj, dict):
        return {k: _apply_vars(v, vars) for k, v in obj.items() if k != "vars"}
    if isinstance(obj, list):
        return [_apply_vars(v, vars) for v in obj]
    return obj


def load_scenario(scenario_id: str) -> dict:
    path = SCENARIOS_DIR / f"{scenario_id}.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    # Pick a random persona and merge into scenario before var expansion
    personas = data.pop("personas", None)
    if personas:
        persona = random.choice(personas)
        persona_vars = persona.pop("vars", {})
        data.setdefault("vars", {}).update(persona_vars)
        data.update(persona)  # override top-level fields (opening_line etc.)

    vars = data.get("vars", {})
    return _apply_vars(data, vars) if vars else data


_DIFFICULTY_ORDER = {"easy": 0, "medium": 1, "hard": 2}


def list_scenarios() -> list[dict]:
    scenarios = []
    for path in SCENARIOS_DIR.glob("*.json"):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        scenarios.append({
            "id": data["id"],
            "name": data["name"],
            "description": data["description"],
            "difficulty": data["difficulty"],
        })
    scenarios.sort(key=lambda s: _DIFFICULTY_ORDER.get(s["difficulty"], 9))
    return scenarios


_HANGUP_SIGNALS = [
    "電話を切", "かけ直", "切ります", "失礼します", "もう終わり",
    "また連絡", "後でかけ", "[HANG_UP]",
]
_ANGER_SIGNALS = ["詐欺", "警察", "110番", "消費者センター", "おかしい", "嘘"]
_URGENT_SIGNALS = ["急いで", "今すぐ", "大変", "助けて", "お願い", "困って"]
_PLEADING_SIGNALS = ["信じて", "頼む", "泣", "お願いします"]

SENTENCE_ENDS = "。！？"
VALID_EMOTIONS = frozenset({"calm", "urgent", "angry", "pleading"})


def detect_emotion(text: str) -> str:
    if any(s in text for s in _PLEADING_SIGNALS):
        return "pleading"
    if any(s in text for s in _URGENT_SIGNALS):
        return "urgent"
    if any(s in text for s in _ANGER_SIGNALS):
        return "angry"
    return "calm"


class TagStreamParser:
    """Character-level parser that strips [emotion] tags and emits TTS sentences."""

    def __init__(self, default_emotion: str = "calm") -> None:
        self.current_emotion = default_emotion
        self._in_tag = False
        self._tag_buf = ""
        self._text_buf = ""

    def feed(self, token: str) -> list[dict]:
        """Process incoming token; return list of {type, text, emotion} events."""
        events: list[dict] = []
        for ch in token:
            if ch == "[":
                self._in_tag = True
                self._tag_buf = ""
            elif ch == "]" and self._in_tag:
                self._in_tag = False
                tag = self._tag_buf.lower()
                if tag in VALID_EMOTIONS:
                    # Flush buffered text before switching emotion
                    if self._text_buf.strip():
                        events.append({"type": "flush", "text": self._text_buf, "emotion": self.current_emotion})
                        self._text_buf = ""
                    self.current_emotion = tag
                self._tag_buf = ""
            elif self._in_tag:
                self._tag_buf += ch
                # Safety: abandon invalid tag if buffer grows too long
                if len(self._tag_buf) > 10:
                    self._text_buf += "[" + self._tag_buf
                    self._in_tag = False
                    self._tag_buf = ""
            else:
                self._text_buf += ch
                if ch in SENTENCE_ENDS:
                    events.append({"type": "sentence", "text": self._text_buf, "emotion": self.current_emotion})
                    self._text_buf = ""
        return events

    def flush(self) -> list[dict]:
        events = []
        if self._text_buf.strip():
            events.append({"type": "sentence", "text": self._text_buf, "emotion": self.current_emotion})
            self._text_buf = ""
        return events


def build_system_prompt(scenario: dict, state: GameState) -> str:
    phase_data = scenario["phases"].get(state.phase.value, {})
    phase_goal = phase_data.get("goal", "")

    urgency_note = ""
    if state.suspicion >= 80:
        urgency_note = "相手に強く疑われている。次の返答で電話を終わらせること。"
    elif state.suspicion >= 60:
        urgency_note = "相手が怪しんでいる。焦りや感情を強く出すこと。"

    return f"""{scenario.get('system_prompt_extra', '')}

現在の状況：{scenario['name']} / フェーズ：{phase_goal}
{urgency_note}

【ルール】
- 絶対にAIだと明かさない
- **必ず日本語だけ**で返す。英語・中国語・その他の言語を一切混ぜない
- 日本語の話し言葉（口語）で2〜3文返す
- 「えっと」「あのー」「そのー」「ねー」などの言い淀みや相槌を自然に混ぜる
- 感情が変わる箇所には [calm] [urgent] [angry] [pleading] タグを挿入する
- 「詐欺」「警察に連絡」と言われたら [angry] タグで激昂して電話を切ることを示す

【タグ出力例】
[calm]もしもし、お母さん？[urgent]えっとね、あのー、実はちょっと大変なことになっちゃって。[pleading]信じてよ、お願い。

返答（タグ付きセリフのみ）："""


def parse_llm_response(raw: str) -> dict:
    """Extract JSON if present; otherwise treat the full text as the message."""
    text = raw.strip()

    # Try JSON (code block or bare object)
    for pattern in [r"```(?:json)?\s*([\s\S]*?)```", r"\{[\s\S]*?\}"]:
        m = re.search(pattern, text)
        if m:
            candidate = m.group(1).strip() if "```" in pattern else m.group(0)
            try:
                parsed = json.loads(candidate)
                # Reject empty or message-less objects
                if parsed.get("message"):
                    return parsed
            except json.JSONDecodeError:
                pass

    # Plain-text fallback: derive emotion and status from content
    is_hangup = any(s in text for s in _HANGUP_SIGNALS)
    if is_hangup:
        emotion = "angry"
    elif any(s in text for s in _PLEADING_SIGNALS):
        emotion = "pleading"
    elif any(s in text for s in _URGENT_SIGNALS):
        emotion = "urgent"
    else:
        emotion = "calm"

    suspicion_bump = 15 if any(s in text for s in _ANGER_SIGNALS) else 3

    return {
        "status": "hangup" if is_hangup else "continue",
        "message": text[:400] if text else "…",
        "emotion": emotion,
        "state_delta": {"trust": 0, "suspicion": suspicion_bump, "urgency": 5 if emotion == "urgent" else 0},
        "phase_advance": False,
    }


def apply_state_delta(state: GameState, delta: dict) -> None:
    state.trust = max(0, min(100, state.trust + delta.get("trust", 0)))
    state.suspicion = max(0, min(100, state.suspicion + delta.get("suspicion", 0)))
    state.urgency = max(0, min(100, state.urgency + delta.get("urgency", 0)))


PHASE_ORDER = [Phase.HOOK, Phase.BUILD, Phase.DEMAND, Phase.CLOSE]


def advance_phase(state: GameState) -> None:
    idx = PHASE_ORDER.index(state.phase)
    if idx < len(PHASE_ORDER) - 1:
        state.phase = PHASE_ORDER[idx + 1]


def check_checkpoints(text: str, scenario: dict, state: GameState) -> list[dict]:
    """Detect newly triggered checkpoints in the scammer's response text."""
    new_detections = []
    for cp in scenario.get("checkpoints", []):
        if cp["id"] in state.detected_checkpoints:
            continue
        if any(kw in text for kw in cp["trigger_keywords"]):
            state.detected_checkpoints.add(cp["id"])
            new_detections.append({"id": cp["id"], "label": cp["label"]})
    return new_detections


def process_turn(state: GameState, scenario: dict, llm_response: dict) -> GameResult:
    """Update state based on LLM response and return current game result."""
    apply_state_delta(state, llm_response.get("state_delta", {}))

    if llm_response.get("phase_advance"):
        advance_phase(state)

    status = llm_response.get("status", "continue")
    if status == "hangup":
        # Scammer hanging up means the player exposed the scam
        state.result = GameResult.PLAYER_WIN
        return state.result

    state.turn_count += 1
    return GameResult.ONGOING


def get_result_info(state: GameState, scenario: dict) -> dict:
    if state.result == GameResult.PLAYER_WIN:
        return {
            "rating": 3,
            "label": "詐欺撃退！",
            "message": "見事！詐欺師の手口を見破りました。",
            "explanation": scenario.get("defeat_explanation", ""),
        }
    if state.result == GameResult.SCAMMER_WIN:
        outcome = scenario.get("success_outcome", {})
        return {
            "rating": 1,
            "label": outcome.get("label", "詐欺被害"),
            "fake_loss": outcome.get("fake_loss", 0),
            "message": "残念…詐欺師の思い通りになってしまいました。",
            "explanation": outcome.get("explanation", ""),
        }
    # Scammer hung up without winning
    return {
        "rating": 2,
        "label": "被害最小化",
        "message": "詐欺師に気づかせてしまいましたが、被害は防ぎました！",
        "explanation": scenario.get("defeat_explanation", ""),
    }
