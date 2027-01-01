# TLS-7 · API, UI and final verification

## Result

Points 3 and 4 implement the approved conversion job contract, shared file picker, both conversion directions, and responsive conversion editor. The existing compression and watermark tools remain available; conversion starts only on explicit submission. No deployment or merge was performed.

## Checks

- Python 3.14.11 with locked dependencies: 95 tests passed, no skips. The complete suite was repeated independently in the cloud. An installed Starlette/httpx deprecation warning and expected malformed-PDF diagnostic appeared; neither failed a test.
- The 27 focused conversion tests cover both real rendering engines, geometry, job lifecycle, output naming, cleanup, and mocked resource/timeout cases.
- Real HTTP: 30 images admitted, 31 rejected; 50,000,000 bytes accepted and 50,000,001 rejected with 413 using both declared length and streaming transfer.
- Chromium at 1280px and touch-enabled 375px: both workflows, drag and keyboard ordering, rotation/removal/addition, PDF 200-page paginated previews and synchronized ranges, ZIP entries, clear, navigation, and interrupted status retries without duplicate uploads.
- `node --check src/toolsku/assets/js/convert.js` and `git diff --check` passed.

Run from the project root with the locked environment and Ghostscript/qpdf/cwebp installed:

```sh
PYTHONPATH=src uv run python -m unittest discover -s tests
node --check src/toolsku/assets/js/convert.js
```

## Representative resource check

Synthetic ten-page, letter-size PDF with photographic noise (4,841,985 bytes), JPG output, one isolated job at a time. Cloud sampling was approximately every 20 ms. These measurements are a local baseline, not production capacity.

| Quality | Elapsed | Peak summed RSS | Peak job storage | ZIP |
|---|---:|---:|---:|---:|
| 150 DPI | 2.68 s | 131.4 MB | 19.1 MB | 9.4 MB |
| 300 DPI | 3.75 s | 134.7 MB | 45.2 MB | 34.4 MB |

## Screenshots (synthetic test files only)

- [Desktop image to PDF](screenshots/1280-images.png)
- [Desktop PDF to images](screenshots/1280-pdf.png)
- [Mobile image to PDF](screenshots/375-images.png)
- [Mobile PDF to images](screenshots/375-pdf.png)

## Release checks before deployment

Verify Ghostscript version and availability in the actual deployment, upstream request limits and private URL logging, single-serving-process or sticky routing for in-memory queues, and peak disk/memory under representative concurrent production traffic. Test on physical devices or additional browsers if needed. No actual production rollout or capacity guarantee is implied.
