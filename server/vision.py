"""OpenAI vision wrapper — judges whether a 3D-print-in-progress photo shows a defect."""

import base64
import hashlib
import json
import os
from pathlib import Path

from openai import OpenAI

_client: OpenAI | None = None
_cache: dict[str, dict] = {}

DEFECT_SCHEMA = {
    "name": "defect_verdict",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "defect": {"type": "boolean"},
            "kind": {
                "type": "string",
                "enum": [
                    "none",
                    "spaghetti",
                    "layer_shift",
                    "warping",
                    "detached",
                    "stringing",
                    "blob",
                    "other",
                ],
            },
            "confidence": {"type": "number"},
            "reasoning": {"type": "string"},
            "recoverable": {
                "type": "boolean",
                "description": (
                    "True only if the print is salvageable by tuning parameters. "
                    "spaghetti / layer_shift / detached are NEVER recoverable. "
                    "stringing / warping (early) / blob may be."
                ),
            },
            "corrections": {
                "type": "array",
                "description": (
                    "Semantic corrections to apply before resume. Empty when not recoverable. "
                    "The server translates each into the appropriate M-code."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {
                            "type": "string",
                            "enum": [
                                "feedrate_percent",  # M220 S<n>  — speed override 50–100
                                "flow_percent",       # M221 S<n>  — flow override 80–110
                                "nozzle_temp_c",      # M104 S<n>  — absolute °C
                                "bed_temp_c",         # M140 S<n>  — absolute °C
                                "fan_percent",        # M106 S<n>  — part fan 0–100
                            ],
                        },
                        "value": {"type": "number"},
                    },
                    "required": ["kind", "value"],
                    "additionalProperties": False,
                },
            },
        },
        "required": [
            "defect",
            "kind",
            "confidence",
            "reasoning",
            "recoverable",
            "corrections",
        ],
        "additionalProperties": False,
    },
}

SYSTEM_PROMPT = """You inspect in-progress FDM 3D prints for failure modes.

Look for: spaghetti (filament tangled in air, not on the part), layer shift (visible horizontal offset between layers), warping (corners lifting off the bed), detachment (part has separated from the bed entirely), heavy stringing, or large blobs.

Return a JSON verdict. Be conservative:
- A print that simply looks incomplete is NOT a defect — partial prints are expected.
- Color, geometry, or design choices you don't recognize are NOT defects.
- Set confidence > 0.85 only when the failure mode is obvious and unambiguous.
- If you cannot see the print clearly (occluded, dark, blurry), return defect=false with low confidence and explain in reasoning.

If defect=true, also decide:
- recoverable: TRUE only for stringing, light warping, or blobs — defects that parameter tweaks can fix in flight. FALSE for spaghetti, layer_shift, detached parts. When defect=false, set recoverable=false.
- corrections: An array of small, conservative parameter changes. Empty array when not recoverable or no defect. Examples:
    * Stringing → [{"kind": "flow_percent", "value": 90}]   (cut flow 10%)
    * Light warping (corners just starting to lift) → [{"kind": "bed_temp_c", "value": 70}, {"kind": "fan_percent", "value": 0}]   (hotter bed, kill cooling)
    * Blob / over-extrusion → [{"kind": "flow_percent", "value": 92}, {"kind": "feedrate_percent", "value": 85}]
  Keep value ranges sane: feedrate_percent 50–100, flow_percent 80–110, nozzle_temp_c 180–250, bed_temp_c 50–85, fan_percent 0–100.
"""


def _client_singleton() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


def judge(image: bytes | str | Path) -> dict:
    """Return {defect, kind, confidence, reasoning}. Cached by sha256 of image bytes."""
    if isinstance(image, (str, Path)):
        image_bytes = Path(image).read_bytes()
    else:
        image_bytes = image

    key = hashlib.sha256(image_bytes).hexdigest()
    if key in _cache:
        return _cache[key]

    b64 = base64.b64encode(image_bytes).decode()
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    resp = _client_singleton().chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Inspect this in-progress 3D print."},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                    },
                ],
            },
        ],
        response_format={"type": "json_schema", "json_schema": DEFECT_SCHEMA},
    )
    verdict = json.loads(resp.choices[0].message.content)
    _cache[key] = verdict
    return verdict


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    load_dotenv()
    path = sys.argv[1] if len(sys.argv) > 1 else "fixtures/bad.jpg"
    print(json.dumps(judge(path), indent=2))
