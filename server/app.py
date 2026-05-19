"""FastAPI entrypoint for the o1 Bridge defect-detection server.

Run:  uv run uvicorn app:app --host 0.0.0.0 --port 8000
"""

import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

import alerter  # noqa: E402
import bambu  # noqa: E402
import vision  # noqa: E402

RUNS_DIR = Path("runs")
RUNS_DIR.mkdir(exist_ok=True)

THRESHOLD = float(os.environ.get("DEFECT_CONFIDENCE_THRESHOLD", "0.75"))


def _armed() -> bool:
    return os.environ.get("ARMED", "false").lower() == "true"


app = FastAPI(title="o1 Bridge defect detector")
app.mount("/static", StaticFiles(directory="static"), name="static")

_history: list[dict] = []


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return Path("static/index.html").read_text()


@app.post("/scan")
async def scan(file: UploadFile = File(...)) -> dict:
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(400, "empty file")

    ts = int(time.time() * 1000)
    image_name = f"{ts}.jpg"
    (RUNS_DIR / image_name).write_bytes(image_bytes)

    try:
        verdict = vision.judge(image_bytes)
    except Exception as e:
        verdict = {
            "defect": False,
            "kind": "error",
            "confidence": 0.0,
            "reasoning": f"vision call failed: {e}",
        }

    actions: dict = {}
    fired = verdict.get("defect") and verdict.get("confidence", 0) >= THRESHOLD
    if fired:
        recoverable = verdict.get("recoverable", False)
        corrections = verdict.get("corrections", []) or []
        if _armed():
            client = bambu.get_client()
            if recoverable and corrections:
                # Self-heal path: inject parameter overrides, keep printing.
                actions["mode"] = "correct"
                actions["corrections"] = client.apply_corrections(corrections)
            else:
                # Catastrophic: pause and wait for a human.
                actions["mode"] = "pause"
                actions["paused"] = client.pause_print()
        else:
            actions["mode"] = "correct" if (recoverable and corrections) else "pause"
            actions["dry_run"] = f"would have {actions['mode']}d (ARMED=false)"
            if recoverable and corrections:
                from bambu import _translate_correction
                actions["dry_run_gcodes"] = [
                    _translate_correction(c) for c in corrections
                ]
        actions["alerts"] = alerter.fire(verdict)

    record = {
        "ts": ts,
        "image_url": f"/runs/{image_name}",
        "verdict": verdict,
        "actions": actions,
        "armed": _armed(),
    }
    (RUNS_DIR / f"{ts}.json").write_text(json.dumps(record, indent=2))
    _history.append(record)
    if len(_history) > 200:
        _history[:] = _history[-200:]
    return record


@app.get("/runs/{name}")
async def get_run(name: str):
    path = RUNS_DIR / name
    if not path.exists() or ".." in name or "/" in name:
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path)


@app.get("/api/history")
async def api_history(limit: int = 20) -> dict:
    return {"runs": _history[-limit:]}


@app.get("/api/latest")
async def api_latest() -> dict:
    return _history[-1] if _history else {}


@app.get("/api/status")
async def api_status() -> dict:
    bambu_c = bambu.get_client()
    return {
        "armed": _armed(),
        "threshold": THRESHOLD,
        "history_count": len(_history),
        "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        "bambu": {
            "configured": bambu_c.configured(),
            "connected": bambu_c._connected.is_set(),
            "last_error": bambu_c.last_error(),
        },
        "esp32_configured": bool(os.environ.get("ESP32_HOST")),
        "slack_configured": bool(os.environ.get("SLACK_WEBHOOK_URL")),
    }


@app.post("/api/test/alert")
async def api_test_alert() -> dict:
    """Manual trigger for the alert fan-out — useful during dev."""
    fake = {
        "defect": True,
        "kind": "spaghetti",
        "confidence": 0.99,
        "reasoning": "Manual test fire — no real print is failing.",
    }
    return alerter.fire(fake)
