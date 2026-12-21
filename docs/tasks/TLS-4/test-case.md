# TLS-4 | Watermark test cases

Use synthetic fixtures only. Prepare a five-page PDF with selectable text, different page sizes, a cropped page and a rotated page. Include a large multipage PDF under 20 MB, static images in every supported format, an EXIF-rotated JPEG and a transparent PNG logo. The [payloads](payload.json) describe multipart fields. Attach each @ value as a local file and send other values as strings.

| ID | Exercise | Expected result |
|---|---|---|
| T01 | Submit both payloads, then try empty files, two sources, exactly 20 MB and one byte over, logo at and above 5 MB, request above 26 MB | Valid payloads and inclusive limits pass. Empty or duplicate inputs return 422. Byte overflows return 413 without leftover files |
| T02 | Omit optional settings, swap kinds, supply blank or multiline text, 120 and 121 characters, invalid color, extra fields, invalid position, repeat with position and out-of-range numeric values | Defaults match the API. Invalid combinations and syntax return 422 |
| T03 | Select all, 1,3-5 and overlapping ranges. Try zero, reversed ranges, pages on images and page 6 on a five-page PDF | Valid selections mark each specified page once. Syntax and image misuse return 422. Page 6 fails in the worker |
| T04 | Apply both kinds at all nine anchors on portrait and landscape inputs, including rotated and cropped fixtures | Placement follows visible edges and center with the defined inset. Single marks fit without clipping or distortion |
| T05 | Try widths 5 and 100, opacity 0 and 100, rotations −180, 45 and 180, colored text and transparent logos | Size respects available space. Zero is invisible. Full opacity preserves intrinsic alpha. Color and angle match settings |
| T06 | Toggle repeat at −30 degrees and then switch back | Grid covers the visible area with clipped edge tiles. Single mode restores one mark. Format, displayed dimensions and supported alpha are preserved |
| T07 | Generate a large PDF with a sparse page selection | Output opens with unchanged page count, geometry and selectable text. Unselected pages look unchanged. Processing avoids full-document rasterization |
| T08 | Post valid jobs concurrently, saturate the queue and poll during processing | Accepted jobs return 202 with distinct IDs. Excess jobs return 503. Status stays responsive and outputs never cross jobs |
| T09 | Download before completion, after success, during expiry and after 15 minutes. Try unknown and compression IDs | Only completed available results return 200 with the documented headers and correct bytes. Active transfers finish. Unavailable downloads and expired status return 404. Inputs and expired files are removed |
| T10 | Try forged extensions, invalid signatures, corrupt files, encrypted PDFs, animation, over 40 MP, timeout and worker failure | Unsupported types return 415. Deep validation and processing failures end in failed with safe messages. No partial download remains. Next job succeeds |
| T11 | Use traversal names and HTML event-handler strings in text and filenames. Send cross-origin POST and inspect logs | Text stays inert, paths stay private and no sensitive values enter logs. Cross-origin POST returns 403. GET never starts a job |
| T12 | Open from tools on desktop and mobile. Use keyboard only, select text or logo, toggle repeat, change pages and settings rapidly | GET returns 200. Controls have labels, visible focus and accessible status. No overflow. Only the latest active preview appears. No file upload occurs before submission |
| T13 | Compare preview with both downloaded examples. Simulate preview failure and retry generation | Anchor, angle, scale and page selection agree within rendering differences. Preview failure leaves submission usable. Failed jobs allow retry |
| T14 | Exercise existing PDF and image compression during generation | Both existing flows still submit, report status and download correctly |
