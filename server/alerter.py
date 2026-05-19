"""Fan out defect notifications to the ESP32 LED handler and Slack."""

import os

import httpx


def fire(verdict: dict) -> dict:
    """Fire all configured alert channels. Returns per-channel summary."""
    summary: dict = {}

    esp32 = os.environ.get("ESP32_HOST")
    if esp32:
        try:
            r = httpx.post(
                f"http://{esp32}/cmd",
                json={"cmd": "alert", "args": {"kind": verdict.get("kind", "unknown")}},
                timeout=2.0,
            )
            summary["esp32"] = {"status": r.status_code, "body": r.text[:200]}
        except Exception as e:
            summary["esp32"] = {"error": str(e)}

    slack_url = os.environ.get("SLACK_WEBHOOK_URL")
    if slack_url:
        try:
            text = (
                f":rotating_light: 3D print defect: *{verdict.get('kind', '?')}* "
                f"(confidence {float(verdict.get('confidence', 0)):.0%}). "
                f"{verdict.get('reasoning', '')}"
            )
            r = httpx.post(slack_url, json={"text": text}, timeout=3.0)
            summary["slack"] = {"status": r.status_code}
        except Exception as e:
            summary["slack"] = {"error": str(e)}

    return summary
