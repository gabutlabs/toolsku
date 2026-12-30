# TLS-10 | PDF compression with custom KB targets

Status: Proposed for review. See [test cases](test-case.md) and [API contract](api-doc.md).

## Story

As a user submitting a PDF to a portal with a KB limit, I want to select a custom target such as 300 KB so that Toolsku only offers a downloadable PDF whose actual file size is at or below that limit.

## Proposed scope

- Keep Recommended, 1 MB, 2 MB and custom whole-number MB options. Add a KB/MB selector inside the existing Custom card, defaulting to MB for compatibility; no redesign. A KB target is a positive whole number from 1 to 50,000 inclusive (matching the maximum input size); MB retains its existing positive whole-number semantics.
- Use decimal units already used by the application: 1 KB = 1,000 bytes; 1 MB = 1,000,000 bytes. 300 KB means at most **300,000 bytes**, not 307,200 and not rounded display size.
- Add optional multipart `custom_size_kb` to POST /api/jobs. For Custom, exactly one nonempty unit field is required; reject both. Presets ignore stale custom fields as before. Keep `custom_size_mb` supported. Reuse the existing public `target_kb` field, with `target_mb` null for KB jobs and the reverse for MB jobs. No image/watermark contract change.
- The compression service already accepts exact bytes and validates candidates with qpdf. Pass KB bytes into that path. Keep the original unchanged when it already meets the cap; otherwise try the existing bounded profiles. Do not return an oversized "best effort" file. A very small target may be impossible without unacceptable quality loss; retain page/content validation, and report a clear failure plus the smallest result in the selected unit (rounded up or accompanied by exact bytes). Do not add rasterization, remove pages, or change quality profiles unless a later approved requirement calls for it.
- Recheck the final on-disk PDF byte count before a targeted job becomes completed; the polling payload and downloadable file must agree. Failed jobs expose no download URL and clean up existing temporary output. Preserve queue bounds, command timeouts, upload size limits, and recommended flow.
- Existing source: `handlers/pdf.py`, `schemas/compression.py`, `services/compression/{jobs,pdf}.py`, `workers/compression.py`, `views/index.html`, `assets/js/app.js` under src/toolsku/. Existing compressor already enforces exact bytes and job manager blocks missed targets; extend rather than duplicate.

## Acceptance criteria

1. User selects KB and enters 300; POST records target_kb=300, target_mb=null and the processor receives 300,000 bytes. A valid PDF of at most 300,000 bytes may be downloaded; 300,001 does not qualify even if the UI rounds to 300 KB.
2. With an exact or smaller valid input, no re-encode is needed; a larger compressible input can be reduced to <=300,000 bytes and still has the same page count. Unreachable target is failed, no link or direct download, with a useful message advising a larger target.
3. Old preset/custom MB clients and recommended mode stay compatible; switching units or selecting a preset cannot send an unintended second custom field.
4. Invalid/missing/ambiguous KB values get HTTP 422 without job admission; client-side feedback is accessible but backend remains authoritative.
5. Desktop and mobile existing card layout remain usable, with labelled unit selector, correct focus, disabled/busy/reset states and no horizontal overflow. Test with keyboard and browser. Error size must not imply that an over-limit result fits.
6. Existing compression and watermark tests remain green; run a real synthetic PDF through upload, polling, download and exact byte check with qpdf/gs available. Report any environment limitation or pre-existing failure independently.

## Security and operational safeguards

- [FastAPI forms and files](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/) guide additive multipart validation. Validate ASCII whole digits and bounded KB before job admission; keep invalid values as data, never interpolate user strings into shell commands.
- [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html): retain existing extension/signature checks, 50 MB streaming upload limit, isolated per-job directory, bounded subprocess attempts/timeouts, PDF integrity checks and attachment/nosniff behavior. No new upload surface.
- Preserve Jinja autoescape and DOM textContent for server/user messages; no new SQL or cookie-based state change. Use synthetic files for tests. Do not switch or deploy production.

## Implementation and review order

Implementation begins only after all required documents are explicitly approved. Each point ends with its focused checks plus the existing automated suite, a review report, and a stop until the next explicit approval.

| Point | Change | Focused cases |
|---|---|---|
| 1 | Add KB request validation and public job target propagation, resolve exact bytes in PDF worker, guard target result by actual file size and use correct unit in failure message. Keep service/quality profiles and other tools unchanged. Update OpenAPI regression and API/worker tests. | T01–T10, T13 |
| 2 | Integrate Custom KB/MB choice in existing PDF form and JS; follow installed antislop core and relevant UI/copy/accessibility/responsive skills; preserve existing visual direction, run delivery gate and capture desktop/mobile evidence. Verify full real PDF flow. | T11–T14 |
| 3 (approved) | Version the PDF template's app.css and app.js URLs together for TLS-10. Preserve the existing layout, form behavior and API. Verify selection after upgrading with cached assets. | T11, T12, T15 |

### Point 3 regression

Chrome reproduced the stuck Recommended highlight and disabled Custom controls when the TLS-10 template loaded pre-TLS-10 assets. The previous script looks for `#custom-size-mb` while the current template uses `#custom-size`. The previous stylesheet also stacks the controls. With current assets all four labels work. The source of the stale files in the reported environment is unconfirmed.

Acceptance requires a normal reload after upgrade to request current assets, update the highlight on each selection and enable both Custom controls only when Custom is selected and the form is idle.

If a discovery changes scope or API behavior, update the affected required documents and obtain approval before further implementation.
