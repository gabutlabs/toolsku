# TLS-7 Point 2 · PDF pages to images

Status: **WAITING_FOR_ALWI_APPROVAL**. Planning only; no implementation is authorized by this document yet.

## Scope

Implement only the backend PDF-to-image direction described in approved Revision 1. Accept one PDF and render selected visible pages through Ghostscript. Return one JPEG/PNG directly for a single selected page, or a ZIP with stable original page numbers for multiple pages. Keep the feature private to the existing Point 1 conversion job infrastructure. Do not add routes, app wiring, API contract edits, UI, or dependencies in this point.

## Contract and limits

- Accept `pages=all` or positive 1-based page numbers and inclusive ascending ranges. Resolve against the source page count, reject out-of-bounds values, deduplicate and sort in source order, and reject more than 100 unique pages before expanding large ranges.
- Accept `format=jpg|png` (default `jpg`) and `quality=standard|high` (default `standard`); render at 150 DPI or 300 DPI respectively.
- Render the entire visible page including vector content, with the PDF page rotation and crop box honored. Do not extract embedded images.
- One selected page produces `page-NNNN.jpg` or `.png`; multiple pages produce a ZIP with those same stable page names. Preserve source order.
- Keep the existing 50,000,000 byte upload cap, per-page 40,000,000 pixel cap, 1,000,000,000 total pixel cap, 200,000,000 byte output cap, 240 second job deadline, queue capacity and 15 minute terminal-result retention. Reject a request or job when a limit is exceeded; do not truncate or reduce DPI.
- Use generated paths in the job’s private temporary directory. Never pass user filenames to Ghostscript or archive entry names. Clean partial page images and ZIP/output files on validation, renderer, archive, timeout, cancellation and shutdown failures. Publish only complete output.

## Small implementation points after approval

1. Extend `src/toolsku/schemas/convert.py` with PDF selection, format and quality validation. Keep image-only settings rejected for PDFs and rotations/page settings rejected for the PDF direction. Ensure range cap checks do not expand huge ranges.
2. Add `src/toolsku/services/convert/pdf_to_images.py` for safe PDF validation, page count and bounded pixel estimates, sequential Ghostscript page rendering, result naming, ZIP assembly and partial-file cleanup. Invoke Ghostscript with a fixed executable, `-dSAFER`, fixed options, validated numeric page arguments, generated output paths, no shell, and child resource limits. Use the 150/300 DPI mapping exactly.
3. Extend `src/toolsku/services/convert/jobs.py` and `src/toolsku/workers/convert.py` only as needed to carry the discriminated conversion settings and output media/filename. Reuse current queue, private storage, killable child, retention and active-download lifecycle; do not introduce a second job manager.
4. Extend `tests/test_convert.py` with focused synthetic PDF tests and real worker-process success/failure checks in isolated `TemporaryDirectory` storage.

## Focused acceptance cases

- Parse `all`, single pages, overlapping ranges and unsorted input into unique ascending page numbers; reject zero, leading-zero syntax if disallowed by the chosen validator, reversed ranges, malformed input, out-of-bounds pages and more than 100 unique pages. A huge range must be rejected without materializing its members.
- On a synthetic PDF with vector text, a bitmap, non-default crop boxes and page rotations, render a subset and verify each image shows the visible page with correct orientation and crop. Never rely on embedded-image extraction.
- Verify default JPG/150 DPI, explicit PNG/150 DPI, JPG/300 DPI and PNG/300 DPI. Check rendered dimensions within normal pixel rounding and verify PNG alpha/background and JPEG output encoding.
- Verify a single selection is a direct image with its original page number in the filename. Verify multiple selections form a readable ZIP, source ordered, deduplicated, with stable four-digit original page names.
- Exercise corrupt, spoofed and encrypted PDFs; oversized page pixel estimates; total pixel and output-byte caps; Ghostscript missing/nonzero exit; timeout and cancellation. Each failure must be generic publicly and leave no partial output or source/intermediate files after job cleanup; the next queued job must still complete.
- Run actual `process_queue` through child `generate` using only synthetic files under a test `TemporaryDirectory`; verify one completed conversion and one failing conversion, output isolation, source cleanup and terminal statuses.

## Planned files

- Modify: `src/toolsku/schemas/convert.py`
- Add: `src/toolsku/services/convert/pdf_to_images.py`
- Modify: `src/toolsku/services/convert/jobs.py`
- Modify: `src/toolsku/workers/convert.py`
- Modify: `tests/test_convert.py`
- No other files are in scope.

## Blockers and verification needed

- Point 1 code currently defines `ImagePdfSettings` and a `ConvertJob.output` path fixed to `converted.pdf`. Approval is needed to make settings/output metadata direction-aware while retaining the single existing manager and queue.
- Revision 1 proposes the pixel, byte and deadline limits but calls some guardrails pending review/load verification. This plan treats the listed values as implementation limits for Point 2 and does not claim rollout capacity; large-input load measurements remain a release check.
- Ghostscript is used by existing watermark tests and was present in the current development environment when checked for Point 1. Target deployment availability and version remain unverified. Implementation should fail closed with a generic job failure if it cannot start.
- No route/API/UI changes are proposed. The approved API document already describes the PDF fields and output forms; if implementation reveals a contract change, stop and revise the approved contract before coding beyond that discovery.

## Approval gate

Alwi’s explicit approval of this exact Point 2 plan is required before implementation. After approval, implement one small point at a time, run the agreed focused tests, present its result for review, and stop at the next review gate.
