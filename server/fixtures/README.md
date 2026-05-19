# Test fixtures

Drop sample JPEGs here for smoke-testing the vision pipeline without the camera:

- `good.jpg` — clean in-progress print
- `bad.jpg` — obvious spaghetti / failed print

Easy sources:
- Google: "3d print spaghetti fail" → save a clear photo
- Reddit r/3Dprinting "print fails" megathreads
- Your own phone, photographing a previous fail

Then test with:

```bash
uv run python vision.py fixtures/bad.jpg
# or
curl -F file=@fixtures/bad.jpg http://localhost:8000/scan | jq
```
