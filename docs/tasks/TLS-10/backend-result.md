# TLS-10 | Point 1 backend review

Status: Implemented locally; awaiting explicit review approval before point 2.

## Changes

- Added the optional PDF custom_size_kb form field, validated 1–50,000 KB and mutually exclusive with MB in custom mode; retained previous preset and MB request behavior.
- Carried target_kb through the existing job and converted decimal KB to exact bytes.
- Kept the existing Ghostscript/qpdf profiles. Rechecked the actual targeted PDF size before publishing a completed job; missed targets fail without a download, and the KB failure message rounds up.
- Updated API and OpenAPI tests. No template, JavaScript, dependency, configuration, or deployment change.

## Verification

- Focused: `uv run --no-sync python -m unittest discover -s tests -p 'test_compression_api.py' -v` — 14 passed.
- Full: `uv run --no-sync python -m unittest discover -s tests -q` — 64 passed, zero failures or skips.
- `git diff --check` — passed.
- Test runner emitted existing Starlette TestClient deprecation warning, expected queue-full logging and invalid-PDF EOF diagnostic; suite passed.
- Mocked exact boundary: 299,999 and 300,000 bytes downloadable, 300,001 bytes failed even when the mocked encoder claimed success; direct download returned 404 and output storage was removed.
- Real PDF API test: Ghostscript 10.08.0, qpdf 12.4.2. Synthetic one-page raster report with text and noisy image content; uploaded through TestClient, checked terminal response and downloaded actual bytes:

  | Target | Input bytes | Output bytes | Job status | Download |
  |---|---:|---:|---|---|
  | 300 KB | 1,701,667 | 199,347 | completed | HTTP 200, valid one-page PDF |
  | 1 KB | 1,701,667 | 48,374 | failed | HTTP 404, no download URL |

- Both source and successful output rendered at 150 dpi. All three synthetic text lines remained readable with expected softening of the raster image. This is one sample, not a universal fidelity or size guarantee.
- Real input already below and exactly at 1,000 bytes returned unchanged. Validation, queue and image/watermark regressions passed.

Browser integration and visual delivery gate remain for point 2 after approval. No push, commit, or production deployment performed.
