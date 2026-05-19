# o1 Bridge — 3D Print Defect Detector

ESP32-CAM watches a Bambu Lab printer mid-print. Frames go to a laptop server which
asks an OpenAI vision model whether the print is failing. If it is — within seconds
— the printer is paused over LAN MQTT and the ESP32 lights up + a Slack message
fires. No human had to be watching.

```
ESP32-CAM ──HTTP POST jpeg──► laptop server ──OpenAI vision──► verdict
                                    │
                                    ├──MQTT pause──► Bambu Lab printer
                                    ├──POST /cmd alert──► ESP32 (LED on)
                                    └──webhook──► Slack
```

## Layout

| Directory | What it is |
|---|---|
| `esp32-starter/` | Firmware. Built on the o1 Bridge starter; adds an ESP32-CAM env, capture+upload loop, and an `alert` command handler. |
| `server/` | Python (FastAPI) orchestrator. Receives images, calls OpenAI, decides, fans out. Includes a dashboard at `/`. |
| `bridge/` | The o1 Bridge kickoff deck (`index.html` + PDF). |

## Quick start (server side)

```bash
cd server
cp .env.example .env          # fill in OPENAI_API_KEY + BAMBU_* + ESP32_HOST + (optional) SLACK_WEBHOOK_URL
uv sync                       # installs FastAPI, openai, paho-mqtt, etc.
uv run uvicorn app:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000> for the live dashboard.

### Smoke-test without the camera

```bash
# vision (needs OPENAI_API_KEY)
uv run python vision.py fixtures/bad.jpg

# end-to-end
curl -F file=@fixtures/bad.jpg http://localhost:8000/scan | jq

# alert fan-out only (needs ESP32_HOST and/or SLACK_WEBHOOK_URL)
curl -X POST http://localhost:8000/api/test/alert | jq
```

## Quick start (ESP32 side — once camera arrives)

> Status: firmware additions land May 20 when the ESP32-CAM arrives. See plan
> `~/.claude/plans/i-have-a-idea-generic-pie.md` for the day-by-day.

```bash
cd esp32-starter
cp src/secrets.h.example src/secrets.h   # fill in WiFi creds + SERVER_HOST
pio run -e esp32cam -t upload            # first flash via USB-TTL
```

After first flash, OTA over WiFi works:

```bash
pio run -e esp32cam -t upload --upload-port o1bridge.local
```

## Bambu LAN setup (one-time)

1. Bambu Handy → printer settings → enable **LAN-only mode** AND **Developer mode**.
2. Record the 8-digit **access code**, the printer **IP**, and the **serial number**.
3. Drop them into `server/.env` as `BAMBU_HOST`, `BAMBU_ACCESS_CODE`, `BAMBU_SERIAL`.
4. Verify: `uv run python bambu.py` — should report `connected=True` within a few seconds.

## Demo-day arming

The server only actually pauses the printer when `ARMED=true` in `.env`. Leave it
unarmed during dev (the dashboard still shows verdicts, the LED/Slack still fire),
flip it for the live demo.

```bash
# in .env
ARMED=true
DEFECT_CONFIDENCE_THRESHOLD=0.75   # raise to be even more conservative
```

## Hackathon context

Built for the **o1 Bridge** week-long hack (May 17–24, 2026). Prize is a Bambu Lab
P1S, so this project's also dogfooding the future hardware. See `bridge/index.html`
for the kickoff deck.
