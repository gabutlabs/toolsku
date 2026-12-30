# TLS-10 | Test cases

Status: Proposed for review. See [plan](plan.md) and [API contract](api-doc.md).

Use decimal units and synthetic PDFs only. Distinguish mocked boundary checks from actual Ghostscript/qpdf verification.

| ID | Scenario | Expected result |
|---|---|---|
| T01 | POST valid PDF, size_option=custom, custom_size_kb=300 | 202; target_kb=300, target_mb=null; worker receives 300000, queued job then terminal state. |
| T02 | KB boundary mocked candidate sizes 299999, 300000 and 300001 bytes | First two complete with target_met=true and download; 300001 fails, target_met=false, no URL, direct GET download 404. Verify actual file byte length, not metadata or rounded UI. Include encoder metadata claiming success while actual output exceeds cap. |
| T03 | Valid PDF already <= target, including exactly target | qpdf validates source; download is byte-identical to input; no unnecessary Ghostscript run. |
| T04 | Synthetic photo-rich PDF larger than 300000, target 300 KB | Real GS/qpdf pipeline produces <=300000 bytes for a known compressible fixture; download parses, page count preserved and output_size equals byte length. Record measured input/output; inspect sample rendering for reasonable quality. |
| T05 | Unreachable target (e.g. fixture with mocked candidates all too large or a valid real PDF with an impossible cap) | Bounded attempts terminate; failed status and no downloadable output, smallest size stated in KB without rounding down; temporary work removed. Real fixture result recorded separately. |
| T06 | Legacy MB custom=3, 1 MB, 2 MB, Recommended | Exact MB conversions unchanged; KB null; recommended has both null and no target. Stale fields ignored for presets/recommended. |
| T07 | KB 1, 50000, 0010; 0, 50001, missing, negative, decimal, signed, whitespace, Unicode digits, nonnumeric or excessively long value | First three accepted (target bytes follow decimal conversion); invalid values 422, no staged job/output. Empty custom fields do not form a target. |
| T08 | Custom both MB and KB nonempty | 422, no job; explicit choose-one-unit feedback. Custom MB existing invalid messages retained where practicable and existing tests updated only for documented changes. |
| T09 | Invalid file, >50 MB upload, missing file, queue full, corrupt or encrypted input, command timeout | Existing error/status behavior, queue recovery and failed cleanup unchanged; no new download from failed input. |
| T10 | Poll/download wrong or not-ready ID; successful KB download | 404 until valid completed PDF; 200 application/pdf attachment, nosniff, byte count equals output_size and <= target. Image/watermark IDs isolated. |
| T11 | Choose Custom then KB 300; switch to MB; select preset; reset | Exactly one correctly named custom value in multipart; MB default on reset; inactive field absent; no stale or silently reinterpreted target (clear value on unit change); unit selector and input disabled outside custom/busy. |
| T12 | Keyboard, desktop/mobile viewport, invalid values and target miss | Labelled inputs, focus visible, errors associated, no overflow; miss message specifies KB and no download; displayed exact or upward rounded failure size never implies success. Capture screenshots and run antislop delivery gate. |
| T13 | Existing tests, OpenAPI multipart contract, image/watermark paths | Full suite green; only additive PDF field and documented custom validation changes; other routes, defaults, response keys and job behavior unchanged. |
| T14 | Browser end-to-end using synthetic compressible PDF and impossible target | Upload, select KB, poll, check download file actual length and page count, then repeat impossible target and verify failure/no download. Record commands, tool versions and limitations. |
| T15 | Cache pre-TLS-10 app.js and app.css under their original URLs. Serve the updated PDF page and assets at the same origin. Reload normally with cache enabled. Click 1 MB, 2 MB, Custom, then Recommended. Repeat on mobile using taps. | Both asset URLs change and load current files. No page errors. Only the chosen card is highlighted. Custom enables size and unit and accepts 300 KB. Recommended disables both and excludes custom values from FormData. |

Run focused unittest or pytest cases matching the project's existing tests, then the full existing suite at each implementation point. Run actual qpdf/Ghostscript tests where installed. Use the browser for UI verification after point 2. Do not claim a mock is an end-to-end compression test.
