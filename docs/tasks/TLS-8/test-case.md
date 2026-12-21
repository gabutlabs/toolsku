# TLS-8 | Backend refactor regression cases

Status: Proposed for review. Use the [implementation sequence](plan.md#implementation-and-review-order) to select focused cases. Run the full automated suite at each checkpoint.

## Setup and comparison

- Before moving production code, use FastAPI TestClient with lifespan enabled. Record the current route table and OpenAPI operations, representative successful responses, validation errors and attachment headers as regression assertions. Compare status, field types, nullability, messages and route names. Normalize generated IDs, timestamps and variable output sizes while checking their format and meaning.
- Generate small synthetic PDFs with selectable text, static JPEG, PNG and WebP images, a transparent logo and malformed files in temporary directories. Use [TLS-4 examples](../TLS-4/payload.json) for watermark requests. Do not use real personal files.
- Use controlled worker outcomes and synchronization events to hold jobs, simulate failures and test admission without timing races. Use real encoders and the watermark subprocess for the end-to-end checks. Use a controlled clock or shortened test-only lifetime for expiry.
- Run `uv run pytest -q` with pytest available in the test environment. If absent, use `uv run --with pytest pytest -q`. Record test counts, skipped tests and reasons. A skipped external integration still needs verification before closing its case.

## T01 | Route inventory and compatibility

Exercise the four page paths and each job family listed in the plan. Compare the route table, operation IDs, parameters, multipart defaults, response definitions and route names before and after migration. Send an unsupported method to each submission path.

**Expected**: Four page routes and nine job routes appear exactly once. FastAPI's own documentation routes remain separate. The same method/path pairs, metadata and response shapes are available. Unsupported methods return 405. GET does not enqueue work.

## T02 | Templates and assets

Request every page, follow the tools links and fetch representative Bootstrap, app CSS, JavaScript, font and PDF worker files. Open the watermark page without selecting a file.

**Expected**: Each page returns 200 HTML. Assets resolve under the named assets mount with the correct media types. The watermark page retains no-store. No upload occurs on load. Template and asset paths work outside the source working directory in T12.

For T03, T04 and T06, compare the exact HTTP status and JSON error body before and after Pydantic validation. Preserve the first reported error for multiple invalid fields. Keep existing FastAPI errors for missing required file parts separate from application errors with a string detail.

## T03 | PDF compression

Submit a valid PDF to POST `/api/jobs` with omitted defaults, recommended, 1, 2 and a positive custom MB value. Try missing, zero, negative, decimal and nonnumeric custom values, an unknown option, an invalid extension and an invalid signature. Check the current PDF header search within the first 1,024 bytes.

**Expected**: Valid jobs return 202 with PDF kind and the existing target values. Custom MB converts to decimal bytes once. Invalid targets return 422. Invalid file type or signature returns 415. Header acceptance matches the baseline. Rejected requests leave no queued job or stored input.

## T04 | Image compression and boundaries

Submit supported images to POST `/api/image-jobs`. Check default source format and explicit jpeg, png and webp conversions. Try custom limits of 9, 10, 50,000 and 50,001 KB, unsupported output and mismatched extension/content. Test both compression sources at 50,000,000 bytes and one byte above. Exercise images at 40,000,000 pixels and one pixel over using synthetic headers where appropriate.

**Expected**: Valid submissions return 202. The selected format, decimal KB conversion, output extension and MIME type match the baseline. Only 10 through 50,000 KB pass custom target validation. Invalid options return 422, mismatched types return 415 and exceeded size or pixel limits return 413. Exact limits pass the size checks.

For both compression forms, ignore unused custom sizes on preset options. Accept leading zeros in custom sizes. Reject signs, spaces, decimals, underscores and non-ASCII digits. For images with both an invalid target and an invalid output format, return the target error first.

## T05 | Compression job lifecycle

Hold a worker, inspect queued and processing responses, then simulate success, an unmet target and an encoder error. Request downloads at each state. Query a PDF ID through image endpoints and vice versa. Submit another job after failure.

**Expected**: The public fields listed in the plan remain present including nulls. Only completed jobs with an existing file expose download_url and return a 200 attachment with the original compressed-name convention and nosniff. Unavailable files and unknown or wrong-kind IDs return 404. An unmet target is failed with target_met false. Failure removes partial files. Inputs are removed after processing and subsequent jobs still run.

## T06 | Watermark submission and output

Run the existing validation, API, image and PDF tests and the [TLS-4 cases](../TLS-4/test-case.md). Exercise text, logos, selected pages, all positions and repetition. Submit duplicate fields, invalid ranges, a page beyond the document, corrupt content, encrypted PDFs and animation. Retest 20 MB source, 5 MB logo and 26 MB complete request boundaries including streamed bodies.

**Expected**: Accepted uploads return 202 with id, status and message. Immediate validation and worker failures occur at the same stages as before. Watermark downloads preserve the source format, fixed file naming, selected pages, geometry, alpha where supported and selectable PDF text. No partial download is available on failure.

## T07 | HTTP and storage safety

Send malformed multipart data, a mismatched Origin on watermark POST, traversal-style names and HTML event-handler strings as file names and watermark text. Inspect resulting paths, rendered output and captured application and access logs. Try unknown, unrelated and expired IDs.

**Expected**: Malformed multipart returns 400 and cross-origin watermark submission returns 403. Untrusted values remain data. No file escapes private storage or overwrites an unrelated file. Watermark URLs, original file names and watermark text are absent from watermark logs. Watermark responses retain no-store, downloads retain attachment and nosniff, and inaccessible jobs return 404.

## T08 | Independent queues and concurrent submission

Hold one running job in each manager. Fill seven compression waiting slots with both kinds, then race concurrent requests for the eighth slot. Verify watermark can still accept work. Release both workers and drain the queues. Repeat with watermark as the saturated queue. Poll status while processing.

**Expected**: PDF and image share capacity. Watermark has its own capacity. Only one submission can take the final slot. Excess requests return 503 without orphaned jobs or directories. Accepted IDs remain unique and results stay associated with their inputs. Status requests remain responsive.

## T09 | Lifespan and cleanup

Start and stop the app twice with isolated temporary storage. Check logger registrations and worker counts. Complete, fail and cancel jobs. Advance the watermark lifetime to 15 minutes while a transfer is open. Test abandoned storage recovery alongside a live service.

**Expected**: Imports do not create workers. Each startup creates one worker per manager and a single set of logging hooks. Shutdown stops workers and releases files and hooks. Expired watermark IDs reject new lookups and downloads. The in-flight transfer finishes before deletion. Failed terminal statuses also expire. Live storage survives recovery. Compression retains its existing lifetime.

## T10 | Real watermark subprocess

Run one image and one PDF job through FastAPI with the real renamed module. Force a timeout and a worker failure, then submit a valid job. Inspect the process invocation and cleanup.

**Expected**: The interpreter resolves `toolsku.workers.watermark`. Both formats produce readable results. Existing CPU, memory, output and time limits remain active. A timed-out process is stopped and reaped. Failed jobs expose a safe message, retain no partial output and do not block the next job.

## T11 | Dependency boundaries

Review imports, router registrations, worker command strings, mocked paths and tests. Import the app and individual service modules in a fresh interpreter. Check that each extracted helper has real callers and focused tests.

**Expected**: Routers register handlers directly. Service and utility code has no HTTP dependencies. There are no circular imports, stale module paths or watermark imports from compression internals. Shared limits have one owner. The managers stay separate and no generic manager is introduced.

## T12 | Package and browser smoke test

Run `uv build`. Install the resulting wheel in an isolated environment outside the checkout. Start `python -m toolsku` and verify the `toolsku.web:app` import. From the tools page, submit PDF compression, image compression and watermark jobs concurrently. Follow status and download each result. Compare with the T01 baseline.

**Expected**: The wheel contains the new packages, worker entry module, templates and static files. Startup and shutdown complete normally. Existing browser flows finish without client changes. Every downloaded file opens with the expected content, name and type. The final route and contract comparison shows no differences.

## Point 9 verification results

- The source checkout and the installed wheel each passed 59 tests and 218 subtests with no skips. Coverage included contention for the last queue slot, independent capacity, timeout recovery, active downloads during expiry, repeated startup and shutdown, and real PDF and image watermark subprocesses.
- `uv build` produced the source distribution and wheel. The wheel was installed outside the checkout. With FastAPI 0.143.0 and Pydantic 2.14.0, the complete OpenAPI document matched the project baseline. A separate fresh install with FastAPI 0.168.4 and Pydantic 2.14.4 added only `format: binary` to the two compression file fields. No dependency constraints were changed.
- The fresh install resolved `toolsku.web:app` from site-packages and started via `python -m toolsku`. Three Chrome tabs navigated from the tools page and submitted synthetic files concurrently. All three flows reached download. The server shut down normally and released both storage directories.

| Browser download | Verified result |
|---|---|
| `compressed-check.pdf` | One readable page with the original selectable text. Size decreased from 1,711,069 to 460,809 bytes. |
| `compressed-photo.png` | A 1200 × 800 PNG with identical RGB pixels. Size decreased from 2,440,201 to 962,578 bytes. |
| `watermarked.png` | A 1200 × 800 PNG with changes confined to the centered watermark area. |

The browser requested a missing `/favicon.ico` (404). The project test run emitted a Starlette TestClient deprecation warning. The wheel test run also emitted an OpenTelemetry deprecation warning. These did not affect the tested flows.
