# TLS-4 | Watermark PDFs and images

Draft for approval. See [API contract](api-doc.md) and [test cases](test-case.md).

## Story and acceptance criteria

As someone sharing a document or photo, I want to preview a text or logo watermark and download a marked copy without processing the entire document on my device.

- Open the watermark tool from the tools page. Choose one PDF, JPG, JPEG, PNG or WebP up to 20 MB. Explain server processing and retention before upload.
- Choose text with a color picker or a logo. Adjust width, opacity (0–100%), rotation (−180° to 180°) and one of nine positions on a 3 × 3 grid. Free dragging is out of scope.
- Optionally enable repeated marks. Default to a single mark. In repeat mode disable position and tile across the visible area with adjustable rotation.
- Apply to all PDF pages by default or select individual pages and ranges. Preserve page count, dimensions, orientation, selectable content and unselected pages. Keep image dimensions in displayed orientation, transparency where supported and original format.
- Update the local preview as settings change. Render only the current page at limited resolution, cancel stale renders and release previous buffers. Allow page navigation. Show unselected pages unmarked. Preview failure must allow submission.
- Upload only on explicit submission. Generate the final file on the server. Show queue, processing, failure and download states. Allow recovery without reloading.

## Proposed decisions for review

[Field definitions](api-doc.md#fields) specify defaults and limits. Use one shared font in preview and generation. Fit the mark proportionally within the requested width and available height after rotation. Use a 3% inset of the shorter visible side for single marks. For repeats, center a grid with a gap of 5% of the shorter side between rotated bounds and clip edge tiles. Normalize PDF crop and rotation and image EXIF orientation before positioning.

Use plain JavaScript and the existing Bootstrap/Jinja layout. Use a locally served PDF.js worker for preview. Evaluate Pillow for images and pypdf with ReportLab overlays for PDFs. Avoid rasterizing whole PDF pages on the server. Reuse overlay resources for identical page geometry.

Follow the compression job pattern with a separate bounded watermark queue, one worker and eight waiting slots. Run expensive parsing and generation outside the event loop with resource limits and a timeout. Keep state in one app process as in compression. Restart loses jobs. Delete inputs on completion or failure and expire results and terminal status after 15 minutes. Defer deletion during active downloads. Clean abandoned temporary data after crashes.

## Security guidance

- [OWASP File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) and [FastAPI forms and files](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/). Limit request bytes before multipart buffering and count each upload while copying. Check extensions, signatures and actual decoded types. Reject malformed files, encrypted PDFs and animated images. Enforce the existing 40 MP decoded limit per image. Isolate work in private random directories outside static assets. Bound CPU, memory and output size. Never execute embedded content. Watermarking does not sanitize a PDF.
- [OWASP XSS](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html) and [Jinja autoescape](https://jinja.palletsprojects.com/en/stable/api/). Enable HTML autoescape, use textContent for dynamic strings and draw text literally. Use fixed download names, attachment disposition, nosniff and no-store. Exclude document contents, text, names and capability URLs from logs including access logs.
- [OWASP CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html). Anonymous jobs use unpredictable UUIDv4 identifiers as bearer capabilities. Reject cross-origin browser submissions and keep GET read-only. Require CSRF protection if cookie authentication is introduced. No SQL changes.

## Implementation and review sequence

After document approval, complete one point, run its checks and wait for explicit approval before the next. Reapprove contract or scope changes first.

1. Define settings, upload limits and page selection validation. Run T01–T03 unit cases.
2. Implement shared layout and image generation. Run T04–T06 on image fixtures.
3. Add PDF overlays and page selection. Run T03–T06 on PDF fixtures and T07.
4. Add job lifecycle and multipart, status and download endpoints. Run T01–T03 and T08–T11 through FastAPI.
5. Add the tool page, navigation, preview and job controls. Run T12–T14, the full automated suite and the antislop Delivery Gate. Capture desktop and mobile screenshots.

Use focused tests under tests/test_*.py and run them with uv run pytest. Use browser checks for visual and interactive behavior.
