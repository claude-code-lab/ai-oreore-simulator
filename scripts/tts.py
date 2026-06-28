"""VOICEVOX TTS client."""

import aiohttp

VOICEVOX_BASE = "http://localhost:50021"

# speaker_id -> (speed_scale, pitch_scale) adjustments per emotion
_SPEED = {"calm": 1.0, "urgent": 1.3, "angry": 1.15, "pleading": 0.9}
_PITCH = {"calm": 0.0, "urgent": 0.0, "angry": 0.05, "pleading": -0.03}

# Scenario voice profiles: scenario_id -> {emotion: speaker_id}
# IDs confirmed against this VOICEVOX installation.
#
# oreore  (息子・若い男性): 白上虎太郎
# kanpu   (市役所職員・事務的): No.7 アナウンス → 激昂時は玄野武宏
# kakusei (債権回収・威圧): 玄野武宏
# keikan  (警察官・権威): 青山龍星
# support (偽ITサポート・事務的外国人風): 春日部つむぎ
# takuhai (偽配達センター・事務的女性): 雨晴はう
# romance (偽外国人医師・甘い懇願): 小夜/SAYO
# toshi   (偽投資アシスタント・知的男性): 剣崎雌雄
SCENARIO_VOICES: dict[str, dict[str, int]] = {
    "oreore": {
        "calm":     12,   # 白上虎太郎:ふつう
        "urgent":   33,   # 白上虎太郎:びくびく
        "angry":    34,   # 白上虎太郎:おこ
        "pleading": 35,   # 白上虎太郎:びえーん
    },
    "kanpu": {
        "calm":     30,   # No.7:アナウンス（公式感）
        "urgent":   11,   # 玄野武宏:ノーマル
        "angry":    40,   # 玄野武宏:ツンギレ
        "pleading": 41,   # 玄野武宏:悲しみ
    },
    "kakusei": {
        "calm":     11,   # 玄野武宏:ノーマル
        "urgent":   40,   # 玄野武宏:ツンギレ
        "angry":    40,   # 玄野武宏:ツンギレ
        "pleading": 41,   # 玄野武宏:悲しみ
    },
    "keikan": {
        "calm":     13,   # 青山龍星:ノーマル
        "urgent":   81,   # 青山龍星:熱血
        "angry":    82,   # 青山龍星:不機嫌
        "pleading": 84,   # 青山龍星:しっとり
    },
    # New scenario voices use confirmed IDs; swap once verified on your install.
    "support": {
        "calm":     30,   # No.7:アナウンス（公式・事務的なサポート感）
        "urgent":   11,   # 玄野武宏:ノーマル
        "angry":    40,   # 玄野武宏:ツンギレ
        "pleading": 30,   # No.7:アナウンス
    },
    "takuhai": {
        "calm":     30,   # No.7:アナウンス（配達センター風）
        "urgent":   11,   # 玄野武宏:ノーマル
        "angry":    40,   # 玄野武宏:ツンギレ
        "pleading": 41,   # 玄野武宏:悲しみ
    },
    "romance": {
        "calm":     12,   # 白上虎太郎:ふつう（若い男性・外国人設定）
        "urgent":   33,   # 白上虎太郎:びくびく
        "angry":    34,   # 白上虎太郎:おこ
        "pleading": 35,   # 白上虎太郎:びえーん（懇願）
    },
    "toshi": {
        "calm":     13,   # 青山龍星:ノーマル（権威ある投資家助手）
        "urgent":   81,   # 青山龍星:熱血
        "angry":    82,   # 青山龍星:不機嫌
        "pleading": 84,   # 青山龍星:しっとり
    },
}

# Fallback when scenario is unknown
_DEFAULT_VOICES: dict[str, int] = {
    "calm": 11, "urgent": 11, "angry": 40, "pleading": 41,
}


def _adjust_pauses(query: dict, emotion: str) -> dict:
    """Tweak pause_mora vowel_length per emotion for natural rhythm."""
    for phrase in query.get("accent_phrases", []):
        pm = phrase.get("pause_mora")
        if not pm:
            continue
        vl = pm.get("vowel_length", 0.1)
        if emotion == "urgent":
            pm["vowel_length"] = max(0.0, vl * 0.45)   # shorter gaps, fast speech
        elif emotion == "angry":
            pm["vowel_length"] = max(0.0, vl * 0.55)   # clipped
        elif emotion == "pleading":
            pm["vowel_length"] = max(vl, 0.30)          # heavier pauses
        # calm: leave default
    return query


async def synthesize(text: str, emotion: str = "calm", scenario_id: str = "") -> bytes:
    """Return WAV bytes for the given text, emotion, and scenario."""
    profile = SCENARIO_VOICES.get(scenario_id, _DEFAULT_VOICES)
    speaker = profile.get(emotion, profile["calm"])

    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{VOICEVOX_BASE}/audio_query",
            params={"text": text, "speaker": speaker},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            resp.raise_for_status()
            query = await resp.json()

        query["speedScale"] = _SPEED.get(emotion, 1.0)
        query["pitchScale"] = _PITCH.get(emotion, 0.0)
        _adjust_pauses(query, emotion)

        async with session.post(
            f"{VOICEVOX_BASE}/synthesis",
            params={"speaker": speaker},
            json=query,
            timeout=aiohttp.ClientTimeout(total=60),
        ) as resp:
            resp.raise_for_status()
            return await resp.read()


async def health_check() -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{VOICEVOX_BASE}/version",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                return resp.status == 200
    except Exception:
        return False
