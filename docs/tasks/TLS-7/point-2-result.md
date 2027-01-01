# TLS-7 Point 2 · Regression result

Status: **WAITING_FOR_ALWI_REVIEW**.

## Verification

Focused conversion suite:

```sh
PYTHONPATH=src /Users/madina/Projects/python/toolsku/.venv/bin/python -m unittest discover -s tests -p test_convert.py -v
```

Result: **27 tests passed**.

Full locally available Python suite:

```sh
PYTHONPATH=src /Users/madina/Projects/python/toolsku/.venv/bin/python -m unittest discover -s tests -v
```

Result: **91 tests passed**. No tests were skipped. The run emitted the installed Starlette `TestClient` httpx deprecation warning; it did not affect results.

## What the checks covered

- Real Ghostscript rendering from synthetic PDFs: crop box, page rotation, vector contents, PNG/JPEG outputs, 150/300 DPI dimensions, direct single-page image, and ordered/deduplicated ZIP entries.
- Real image-to-PDF conversion and PDF-to-image job execution through `process_queue` and the child worker, including success, invalid input cleanup, and an image input named `page-0001.jpg`.
- Request limits, selection parsing and page caps; geometry and pixel bounds; private temporary output, partial cleanup, queue cancellation, job expiry and active downloads.
- Mocked process-group timeout/cancellation races, output discovery, renderer failure, output/scratch budget checks, and all-pages rejection before page-list expansion.

## Files for review

- `docs/tasks/TLS-7/point-2-plan.md`
- `docs/tasks/TLS-7/point-2-result.md`
- `src/toolsku/schemas/convert.py`
- `src/toolsku/services/convert/images_to_pdf.py`
- `src/toolsku/services/convert/jobs.py`
- `src/toolsku/services/convert/pdf_to_images.py`
- `src/toolsku/workers/convert.py`
- `tests/test_convert.py`

The previously approved `plan.md`, `test-case.md` and `api-doc.md` were preserved. The result document is separate from those approved Revision 1 documents.

## Release gaps

- No convert routes, API integration, app wiring, or UI are implemented, so the feature is not reachable by users.
- Ghostscript availability and version on deployment targets are unverified. Local tests used the installed Ghostscript.
- Representative production input load, peak memory, temporary disk and latency have not been measured. Passing synthetic tests does not establish rollout capacity.
- Existing API contract behavior and deployment topology remain unverified until their later approved points.
