"""Bambu Lab LAN MQTT wrapper — pause/resume/state for a printer with LAN+Dev mode enabled.

Broker: mqtts://<printer-ip>:8883 with self-signed TLS.
Auth: user='bblp', password=<access code from printer settings>.
Topics: device/<serial>/report (sub), device/<serial>/request (pub).
"""

import json
import os
import ssl
import threading
import time

import paho.mqtt.client as mqtt


class BambuClient:
    def __init__(self) -> None:
        self.host = os.environ.get("BAMBU_HOST")
        self.code = os.environ.get("BAMBU_ACCESS_CODE")
        self.serial = os.environ.get("BAMBU_SERIAL")
        self._state: dict = {}
        self._client: mqtt.Client | None = None
        self._connected = threading.Event()
        self._last_err: str | None = None

    def configured(self) -> bool:
        return bool(self.host and self.code and self.serial)

    def _make_client(self) -> mqtt.Client:
        c = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"o1bridge-{int(time.time())}",
        )
        c.username_pw_set("bblp", self.code)
        c.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        c.tls_insecure_set(True)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        return c

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            client.subscribe(f"device/{self.serial}/report")
            self._connected.set()
        else:
            self._last_err = f"connect rc={reason_code}"

    def _on_message(self, client, userdata, msg):
        try:
            self._state.update(json.loads(msg.payload))
        except Exception as e:
            self._last_err = f"bad payload: {e}"

    def connect(self, timeout: float = 5.0) -> bool:
        if not self.configured():
            self._last_err = "BAMBU_HOST/BAMBU_ACCESS_CODE/BAMBU_SERIAL not set"
            return False
        self._client = self._make_client()
        try:
            self._client.connect(self.host, 8883, keepalive=60)
            self._client.loop_start()
            ok = self._connected.wait(timeout)
            if not ok:
                self._last_err = f"connect timeout after {timeout}s"
            return ok
        except Exception as e:
            self._last_err = f"connect failed: {e}"
            return False

    def publish(self, payload: dict) -> bool:
        if not self._client or not self._connected.is_set():
            return False
        topic = f"device/{self.serial}/request"
        info = self._client.publish(topic, json.dumps(payload), qos=0)
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def pause_print(self) -> bool:
        return self.publish({"print": {"command": "pause", "sequence_id": "0"}})

    def resume_print(self) -> bool:
        return self.publish({"print": {"command": "resume", "sequence_id": "0"}})

    def gcode_line(self, line: str) -> bool:
        """Inject a single raw G-code line into the running print."""
        return self.publish(
            {
                "print": {
                    "command": "gcode_line",
                    "param": line if line.endswith("\n") else line + "\n",
                    "sequence_id": "1",
                }
            }
        )

    def apply_corrections(self, corrections: list[dict]) -> dict:
        """Translate semantic corrections from the vision model into M-codes
        and publish them. Returns {gcodes: [...], sent: bool}."""
        gcodes = [_translate_correction(c) for c in corrections]
        gcodes = [g for g in gcodes if g]
        sent_all = True
        for line in gcodes:
            ok = self.gcode_line(line)
            sent_all = sent_all and ok
        return {"gcodes": gcodes, "sent": sent_all}

    def get_state(self) -> dict:
        return dict(self._state)

    def last_error(self) -> str | None:
        return self._last_err


_CORRECTION_TRANSLATORS = {
    "feedrate_percent": lambda v: f"M220 S{int(max(50, min(100, v)))}",
    "flow_percent":     lambda v: f"M221 S{int(max(80, min(110, v)))}",
    "nozzle_temp_c":    lambda v: f"M104 S{int(max(180, min(260, v)))}",
    "bed_temp_c":       lambda v: f"M140 S{int(max(40,  min(90,  v)))}",
    "fan_percent":      lambda v: f"M106 S{int(max(0,   min(100, v)) * 255 / 100)}",
}


def _translate_correction(corr: dict) -> str | None:
    kind = corr.get("kind")
    value = corr.get("value")
    translator = _CORRECTION_TRANSLATORS.get(kind)
    if translator is None or value is None:
        return None
    return translator(value)


_singleton: BambuClient | None = None


def get_client() -> BambuClient:
    global _singleton
    if _singleton is None:
        _singleton = BambuClient()
        if _singleton.configured():
            _singleton.connect()
    return _singleton


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    c = get_client()
    print(f"configured={c.configured()} connected={c._connected.is_set()} err={c.last_error()}")
    print(json.dumps(c.get_state(), indent=2)[:500])
