"""FastAPI server — stream Chaos vs SRE agent events over WebSocket."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from threading import Thread
from typing import Any

from envs import load_project_env
load_project_env()

import tools.domain  # noqa — register tools
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from chaos.engine import ChaosEngine
from chaos.scenarios import build_registry
from scoring.engine import ScoringEngine, RunRecord, generate_report

_HERE = Path(__file__).parent
_STATIC = _HERE / "static"
app = FastAPI(title="System Lifecycle Agent", version="0.1.0")
app.mount("/static", StaticFiles(directory=_STATIC), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/scenarios")
async def list_scenarios() -> JSONResponse:
    reg = build_registry()
    return JSONResponse([
        {"id": s.id, "name": s.name, "description": s.description, "severity": s.severity,
         "expected_fix_type": s.scoring_hook().expected_fix_type,
         "blast_radius": s.scoring_hook().blast_radius}
        for s in reg
    ])


@app.get("/api/tools")
async def list_tools() -> JSONResponse:
    from agent.tool import get_tools
    return JSONResponse([
        {"name": t.name, "description": t.description}
        for t in get_tools()
    ])


# ----------------------------------------------------------------- WebSocket
@app.websocket("/api/stream")
async def stream(ws: WebSocket) -> None:
    await ws.accept()
    try:
        first = await ws.receive_json()
    except (WebSocketDisconnect, json.JSONDecodeError):
        await ws.close()
        return

    scenario = (first.get("scenario") or "all").strip()
    rounds = int(first.get("rounds", 1))

    loop = asyncio.get_event_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    def on_event(ev: dict[str, Any]) -> None:
        try:
            asyncio.run_coroutine_threadsafe(queue.put(ev), loop)
        except RuntimeError:
            pass

    def run_demo_in_thread() -> None:
        try:
            from demo import run_one_scenario
            engine = ChaosEngine()
            scorer = ScoringEngine()
            reg = build_registry()
            scenario_ids = reg.list_ids() if scenario == "all" else [scenario]

            for rn in range(1, rounds + 1):
                for sid in scenario_ids:
                    on_event({"type": "round_start", "round": rn, "scenario": sid})
                    rec = run_one_scenario(sid, on_event=on_event)
                    scorer.record(rec)
                    on_event({"type": "round_done", "round": rn, "scenario": sid, "recovered": rec.recovered})

            score = scorer.calculate()
            on_event({"type": "score_final", "score": score.score, "grade": score.grade,
                       "recovery_rate": score.recovery_rate, "mttr": score.avg_recovery_time_s,
                       "llm_calls": score.total_llm_calls, "cost": score.total_cost_estimate})
            if rounds > 1 or scenario == "all":
                on_event({"type": "report", "text": generate_report(score)})
        except Exception as e:
            on_event({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            on_event({"type": "done"})

    Thread(target=run_demo_in_thread, daemon=True).start()
    try:
        while True:
            event = await queue.get()
            await ws.send_json(event)
            if event.get("type") == "done":
                break
    except WebSocketDisconnect:
        return
    finally:
        try:
            await ws.close()
        except RuntimeError:
            pass
