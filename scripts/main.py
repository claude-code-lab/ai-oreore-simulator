"""FastAPI server: REST + WebSocket entry point."""

import asyncio
import os
import uuid
import webbrowser
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from game import (
    GameResult,
    GameState,
    TagStreamParser,
    build_system_prompt,
    check_checkpoints,
    get_result_info,
    list_scenarios,
    load_scenario,
    parse_llm_response,
    process_turn,
)
from llm import DEFAULT_MODEL, chat_stream, health_check as llm_health
from tts import health_check as tts_health, synthesize

app = FastAPI(title="AIオレオレ詐欺シミュレーター")

WEB_DIR = Path(__file__).parent.parent / "web"
app.mount("/web", StaticFiles(directory=WEB_DIR), name="web")

_sessions: dict[str, tuple[GameState, dict]] = {}
_audio_cache: dict[str, bytes] = {}  # temporary WAV store keyed by UUID


@app.get("/")
async def root():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@app.get("/api/health")
async def health():
    return {
        "ollama": await llm_health(),
        "voicevox": await tts_health(),
        "model": DEFAULT_MODEL,
    }


@app.get("/api/scenarios")
async def scenarios():
    return list_scenarios()


@app.post("/api/session")
async def create_session(body: dict):
    scenario_id = body.get("scenario_id", "oreore")
    scenario = load_scenario(scenario_id)
    state = GameState(scenario_id=scenario_id)
    session_id = str(uuid.uuid4())
    _sessions[session_id] = (state, scenario)
    return {
        "session_id": session_id,
        "scammer_name": scenario["scammer_name"],
        "opening_line": scenario["opening_line"],
        "opening_emotion": scenario["opening_emotion"],
        "required_checkpoints": scenario.get("required_checkpoints", 0),
        "checkpoints": [{"id": cp["id"], "label": cp["label"]} for cp in scenario.get("checkpoints", [])],
    }


@app.get("/api/audio/{chunk_id}")
async def serve_audio_chunk(chunk_id: str):
    wav = _audio_cache.pop(chunk_id, None)
    if wav is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return _wav_response(wav)


@app.get("/api/session/{session_id}/audio_opening")
async def opening_audio(session_id: str):
    if session_id not in _sessions:
        return JSONResponse({"error": "session not found"}, status_code=404)
    state, scenario = _sessions[session_id]
    wav = await synthesize(scenario["opening_line"], scenario["opening_emotion"], state.scenario_id)
    return _wav_response(wav)


@app.websocket("/ws/{session_id}")
async def ws_handler(websocket: WebSocket, session_id: str):
    await websocket.accept()

    if session_id not in _sessions:
        await websocket.send_json({"type": "error", "message": "session not found"})
        await websocket.close()
        return

    state, scenario = _sessions[session_id]

    try:
        while True:
            data = await websocket.receive_json()
            player_text = data.get("text", "").strip()
            if not player_text:
                continue

            state.history.append({"role": "user", "content": player_text})
            system_prompt = build_system_prompt(scenario, state)
            await websocket.send_json({"type": "thinking"})

            # ── Streaming LLM + tag-aware TTS pipeline ────────────────────
            full_raw = ""

            # Base emotion from game state (TagStreamParser will override per tag)
            if state.suspicion >= 80:
                turn_emotion = "angry"
            elif state.suspicion >= 50 or state.urgency >= 60:
                turn_emotion = "urgent"
            elif state.urgency >= 30:
                turn_emotion = "pleading"
            else:
                turn_emotion = "calm"

            parser = TagStreamParser(default_emotion=turn_emotion)

            async def flush_tts(text: str, emotion: str) -> None:
                text = text.strip()
                if not text:
                    return
                try:
                    wav = await asyncio.wait_for(
                        synthesize(text, emotion, state.scenario_id),
                        timeout=15,
                    )
                    chunk_id = str(uuid.uuid4())
                    _audio_cache[chunk_id] = wav
                    await websocket.send_json({
                        "type": "audio_chunk",
                        "url": f"/api/audio/{chunk_id}",
                    })
                    print(f"[TTS] {emotion} {len(wav)}B  {text[:30]!r}")
                except Exception as e:
                    print(f"[TTS] skip: {e}")

            print(f"[LLM] streaming (turn={state.turn_count}, base={turn_emotion})...")
            try:
                async with asyncio.timeout(60):
                    async for token in chat_stream(system_prompt, state.history, DEFAULT_MODEL):
                        full_raw += token
                        # Send raw token to client ([tag] markers stripped in JS)
                        await websocket.send_json({"type": "token", "text": token})
                        # Feed to parser; emit TTS chunks per sentence/tag boundary
                        for event in parser.feed(token):
                            await flush_tts(event["text"], event["emotion"])

                # Flush parser remainder
                for event in parser.flush():
                    await flush_tts(event["text"], event["emotion"])

            except asyncio.TimeoutError:
                print("[LLM] TIMEOUT after 60s")
                await websocket.send_json({
                    "type": "error",
                    "message": "LLMの応答がタイムアウトしました。もう一度お試しください。",
                })
                continue
            except Exception as e:
                print(f"[LLM] ERROR: {e}")
                await websocket.send_json({"type": "error", "message": str(e)})
                continue

            print(f"[LLM] done: {full_raw[:60]!r}")

            # Detect newly triggered checkpoints from scammer's response
            new_cps = check_checkpoints(full_raw, scenario, state)
            for cp in new_cps:
                await websocket.send_json({
                    "type": "checkpoint_detected",
                    "id": cp["id"],
                    "label": cp["label"],
                    "detected": len(state.detected_checkpoints),
                    "required": scenario.get("required_checkpoints", 0),
                })

            # Parse full response to update game state
            llm_data = parse_llm_response(full_raw)
            state.history.append({"role": "assistant", "content": full_raw})
            result = process_turn(state, scenario, llm_data)

            # Signal end of turn (text + state, audio already streamed)
            await websocket.send_json({
                "type": "message_done",
                "message": full_raw,
                "emotion": llm_data.get("emotion", "calm"),
                "state": {
                    "trust": state.trust,
                    "suspicion": state.suspicion,
                    "urgency": state.urgency,
                    "phase": state.phase.value,
                },
            })

            if result != GameResult.ONGOING:
                result_info = get_result_info(state, scenario)
                await websocket.send_json({
                    "type": "game_over",
                    "result": result.value,
                    "info": result_info,
                })
                break

    except WebSocketDisconnect:
        pass
    finally:
        _sessions.pop(session_id, None)


def _wav_response(wav_bytes: bytes):
    return Response(content=wav_bytes, media_type="audio/wav")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8765))

    def _open_browser():
        import threading
        import time

        def _open():
            time.sleep(1.5)
            webbrowser.open(f"http://localhost:{port}")

        threading.Thread(target=_open, daemon=True).start()

    if os.environ.get("NO_BROWSER", "") == "":
        _open_browser()

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
