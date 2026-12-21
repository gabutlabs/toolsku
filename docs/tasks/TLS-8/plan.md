# TLS-8 | Refactor the backend project structure

Status: Proposed for review. See [test cases](test-case.md).

## Story

As a Toolsku maintainer, I want to find the HTTP handler, processing logic and job lifecycle for a tool without tracing unrelated features through the same file. Existing users must be able to submit, monitor and download their files without changing clients.

Today, `web.py` owns application setup, page rendering, compression endpoints, validation, logging and the compression queue. Watermark modules import the image pixel limit and command timeout from `compression.py`. The watermark subprocess also depends on a module name stored as a string.

## Agreed scope

Reorganize the Python backend under `src/toolsku/`. Keep `toolsku.web:app`, `toolsku.main()`, `python -m toolsku`, assets, templates and browser code unchanged in behavior. Preserve the current in-memory deployment model. No shared job manager, base service, repository layer, database, new dependency or frontend redesign.

### Target ownership

| Location | Responsibility |
|---|---|
| `web.py` | Create the FastAPI app, attach lifespan, mount assets and include routers. Keep the existing import path. |
| `core/constants.py` | Own genuinely shared values, initially the 40,000,000-pixel limit and 240-second timeout. Keep feature policies local. |
| `core/logging.py`, `core/lifespan.py` | Configure daily logs, start and stop both managers, release resources and connect app state. |
| `routers/{page,pdf,image,watermark}.py` | Register handler functions directly with `APIRouter.add_api_route()`. Preserve methods, names, paths, status codes, response classes and generated API metadata. |
| `handlers/{page,pdf,image,watermark}.py` | Act as controllers. Read HTTP inputs, enforce transport rules, call services and translate results or errors into existing HTML, JSON and file responses. |
| `schemas/{compression,watermark}.py` | Keep input validation and data shapes close to their features. Retain internal dataclasses. Use Pydantic at HTTP boundaries only where coercion, defaults and errors stay compatible. |
| `services/compression/{pdf,image,jobs}.py` | Move PDF and image processing from `compression.py`. Manage compression job admission, lookup, target outcomes and cleanup together. |
| `services/watermark/{pdf,image,layout,jobs}.py` | Move watermark rendering, geometry, admission, lookup, expiry and active-download tracking here. |
| `workers/{compression,watermark}.py` | Keep compression work off the event loop. Preserve watermark subprocess execution, timeouts and resource limits. Update the launch target to `toolsku.workers.watermark` in the same change as the move. |
| `utils/{file,image,subprocess}.py` | Extract only shared, framework-independent mechanics such as bounded copying or image inspection where behavior matches. Keep format policy, error messages and feature-specific commands with their owners. Create modules only with concrete callers. |

Use functions by default and classes for stateful responsibilities. Handlers receive request-scoped dependencies and access the managers created by lifespan. Services, workers and utilities must not import the FastAPI app, HTTP exceptions or response types. Keep job records and queue operations feature-specific. Avoid circular imports and pass processing inputs explicitly. Update tests, patch targets, package imports and runtime module strings alongside each move.

### Compatibility boundaries and fields

| Surface | Behavior to retain |
|---|---|
| GET pages and static files | `/`, `/pdf`, `/images`, `/watermark` and the named `/assets` mount. Preserve template lookup and cache headers. |
| PDF compression | POST `/api/jobs` accepts multipart `file`, `size_option` (recommended, 1, 2 or custom) and `custom_size_mb` (positive whole MB for custom). |
| Image compression | POST `/api/image-jobs` accepts `file`, `size_option` (recommended or custom), `custom_size_kb` (10–50,000) and `output_format` (source, jpeg, png or webp). |
| Watermark | POST `/api/watermark-jobs` retains `file`, `kind`, `text`, `color`, `logo`, `size`, `opacity`, `rotation`, `repeat`, `position` and `pages`. Preserve defaults, exclusions and validation timing from the [TLS-4 contract](../TLS-4/api-doc.md). |
| All job families | POST returns 202 on admission. GET `/{job_id}` and GET `/{job_id}/download` remain relative to each family. Preserve ID formats, error details, status transitions, file names, MIME types and download eligibility. |
| Compression responses | Keep `id`, `status`, `filename`, `kind`, `original_size`, `output_size`, `target_mb`, `target_kb`, `target_met`, `output_format`, `message` and `download_url`, including nulls. |
| Watermark responses | Keep `id`, `status` and `message`. Keep private responses marked `no-store`. |

No API contract changes or new reusable payloads are planned. Reuse [TLS-4 multipart examples](../TLS-4/payload.json) and synthetic compression fixtures. If a contract change becomes necessary, stop, document the proposed change including an API document and obtain approval first.

## Security and operational safeguards

- [FastAPI routers](https://fastapi.tiangolo.com/tutorial/bigger-applications/) and [lifespan](https://fastapi.tiangolo.com/advanced/events/) guide direct route registration and application-owned startup and shutdown. Register each endpoint once. Do not start tasks on import.
- [OWASP File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) guides extension, signature, decoded-size and byte checks, private storage and cleanup. Retain compression's 50 MB source limit and watermark's 20 MB source, 5 MB logo and 26 MB request limits. Preserve distinct signature rules, streaming reads, safe paths and subprocess bounds.
- [OWASP XSS](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html) and [Jinja autoescape](https://jinja.palletsprojects.com/en/stable/api/#autoescaping) guide safe HTML rendering. Keep untrusted names and watermark text inert. Preserve attachment disposition and nosniff. Keep watermark content and capability URLs out of logs.
- [OWASP CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) guides origin checks. Keep anonymous access and the watermark POST origin check. GET must not submit jobs. No cookie authentication or SQL is introduced.

## Acceptance criteria

1. All four pages and nine application API routes retain their behavior. Existing clients and the packaged entry point work without edits.
2. Each layer follows the ownership table. No watermark import depends on compression internals. No empty abstractions or duplicate forwarding endpoints remain.
3. PDF and image compression share one manager and queue. Watermark retains a separate manager and queue. Each queue keeps eight waiting slots. A full queue does not block the other manager.
4. Submission remains race-safe. Workers release inputs, failures leave no downloadable partial files and active watermark downloads survive expiry. No new full-file buffering or blocking conversion runs on the event loop.
5. All checks in the [test matrix](test-case.md) pass. Record any environment limitations or pre-existing failures separately.

## Implementation and review order

Each point ends with the listed checks, a review summary and a stop for explicit approval. Run the existing automated suite after every point. Keep the application runnable between points.

| Point | Change | Focused cases |
|---|---|---|
| 1 | Record the current route and response baseline. Add missing compression and lifecycle regression tests before moving production code. | T01–T08 |
| 2 | Move shared constants and logging. Extract only verified common low-level helpers and remove watermark imports from compression. | T04, T07, T09, T11 |
| 3 | Move PDF/image processing and validate compression form settings with Pydantic request models. Keep multipart signatures, field precedence, error details and log reasons unchanged. | T03–T05, T11 |
| 4 | Isolate the compression manager and worker. Preserve shared PDF/image queue behavior. | T05, T08, T09 |
| 5 | Move watermark schemas, image, PDF and layout logic. Use Pydantic for watermark request settings after duplicate-field checks. Preserve streaming limits, error responses and worker-side validation timing. Update imports and test patches. | T06, T07, T11 |
| 6 | Move the watermark manager and worker together with the subprocess target. | T06–T10 |
| 7 | Register page and compression routers with their handlers, retaining existing HTTP contracts. | T01–T05, T08 |
| 8 | Register watermark handlers and router. Finish lifespan extraction and trim web.py to app setup. | T01, T06–T11 |
| 9 | Verify the installed package, imports, concurrent workflows and final compatibility against point 1. | T01–T12 |

Implementation starts only after both task documents receive explicit approval. Changes to approved scope require renewed approval.
