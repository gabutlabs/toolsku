# TLS-7 · Convert files

Revision 1 · Proposal for Alwi's review

## Story and scope

As a Toolsku user on a phone or desktop, I want to drop files once and get a PDF from my photos or images of selected PDF pages. The backend does all final conversion so device power does not determine output quality.

Add one Convert files entry alongside the current three tools and a GET /convert page with the existing All tools navigation. No manual mode picker. Detect a single PDF or one to thirty JPG/JPEG, PNG or WebP files. Validate independently on the server. Reject mixed input, multiple PDFs, encrypted PDFs and unsupported content with an actionable error. Render PDF pages, never extract embedded images. No OCR, account, persistent library or external conversion service.

## Experience and proposed defaults

- One accessible file picker and drop area. Show detected direction, file count and combined size. Allow clearing and starting over. Upload once on explicit Convert. Display queued, processing, completed and failed states, then stop status checks at a terminal state or expiry. Never auto-resubmit an upload.
- Images → one PDF. Show small previews in output order. Support drag reorder, keyboard/touch move controls, remove, add and rotate clockwise by 90° per image. Preserve rotations through reorder. Apply EXIF orientation once before user rotation. One image per page, fit and center without cropping or stretching. Flatten transparency on white.
- Page size Original (default), A4 or Letter. Original uses oriented pixel dimensions at a consistent proposed 96 pixels/inch. A4 and Letter use standard paper dimensions. Auto follows each rotated image. Portrait or Landscape orders the sheet dimensions without rotating the content again. None (default), Small (5 mm) and Large (10 mm) are equal margins on all sides. For Original add margins around the image area. For fixed paper inset the printable area.
- PDF → JPG (default) or PNG. Show numbered low-resolution thumbnails only as needed using existing PDF.js patterns. Select All or specific pages by thumbnail or range such as 1,3-5. Keep selections synchronized. Return selected pages once in source order. Standard (default) means 150 DPI, High means 300 DPI. A single selected page downloads directly. Multiple pages download as one ZIP with stable original page numbers.
- Keep previews bounded on phones. Limit simultaneous decoding, evict offscreen canvases, cancel stale renders and revoke object URLs when removed. A failed preview must leave a clear retry or selection path. Keep controls usable without drag gestures. Match Toolsku typography and layout. Resolve installed Antislop mode and visual direction before UI work. Review copy, keyboard focus, touch, mobile layout and the Delivery Gate before screenshots.

## Processing and safeguards

Follow the FastAPI router, handler, schema, service and worker separation already used for watermarking. Reuse safe upload, queue and download patterns without refactoring unrelated tools. Use Pillow and ReportLab for images and Ghostscript for selected PDF page rendering. Verify installed capabilities before implementation. No dependency installation or deployment is included.

- Agreed limits: 50,000,000 combined file bytes, up to 30 images, at most 100 selected PDF pages and 240 seconds total processing time per job. A longer PDF may use a valid subset. Never silently truncate or lower quality.
- Proposed guardrails pending review and load verification: 51,000,000 bytes for the complete multipart request, 40 million pixels per image or rendered page, 1 billion total pixels per job and 200 MB final output. Enforce a separate bounded temporary-storage budget including partial archive and page. Reject unreasonable dimensions before allocation. Measure memory, disk and latency at both DPI settings before rollout.
- Match watermark's process-local queue pattern. Start with one conversion at a time and eight waiting or uploading per process. Reserve before body parsing. Run CPU-intensive work outside the API event loop with a killable deadline. Process one file/page at a time and add pages to the ZIP incrementally. Clean partial files after errors, cancellation, timeout or shutdown. No partial download.
- Use generated job IDs and private directories outside web assets. Remove input/intermediates after processing. Expire terminal job records and outputs after 15 minutes while allowing already-started downloads to finish. Follow existing cleanup for abandoned directories. In-memory state needs a single serving process or sticky routing. Verify deployment topology before release.
- Validate origins per existing upload policy, enforce parser and streamed limits even without Content-Length, reject unexpected fields and duplicate scalar fields. Check allowed extensions, content signatures and decoder validity. Reject unsupported multi-frame images. Keep Ghostscript in safer mode with fixed options, validated numeric pages, generated paths, no shell and restricted process resources. Never interpolate filenames into commands, archive paths or HTML. Use text nodes and Jinja autoescape. Keep files, filenames and job access URLs out of logs. No-store responses and generic failure messages. No GET-triggered conversion.
- References: [OWASP file upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html), [FastAPI uploaded files](https://fastapi.tiangolo.com/tutorial/request-files/), [Starlette request limits](https://www.starlette.io/requests/), [Ghostscript usage](https://ghostscript.readthedocs.io/en/latest/Use.html).

## Review points

1. Implement request constraints, job lifecycle and image-to-PDF backend with focused tests. Keep the feature unadvertised until both directions are ready.
2. Add selected-page PDF rendering, direct image and ZIP output. Verify failure containment and limits.
3. Expose the [job contract](api-doc.md) for both directions and verify upload, status, download, expiry and isolation.
4. Add the homepage entry and responsive conversion page, integrate both modes and capture desktop/mobile screenshots. Verify [acceptance cases](test-case.md) and regressions.

Stop after each point for Alwi's review. Obtain approval for all three documents before coding. Material scope or contract changes require fresh approval. No commit, push or deployment in this proposal.
