# TLS-7 · Acceptance cases

Revision 1 · Proposed, not executed. Use synthetic inputs, isolated temporary storage and a controlled job clock. Exercise actual conversion engines for representative outputs. Use bounded fakes for timeouts and extreme dimensions.

| ID | Steps | Expected result |
|---|---|---|
| 01 | Open home, choose Convert files and navigate back. Smoke existing tools. | One new /convert entry. Existing compression and watermark navigation unchanged. |
| 02 | Pick and drop a PDF, clear it, then add JPG, JPEG, PNG and WebP images. | Correct options appear automatically. Reset clears stale previews, selections and job state. |
| 03 | Mix PDF and images, add two PDFs or send an empty request directly. | Clear rejection in UI and API. No job or residual uploads. |
| 04 | Upload 30 images, then 31. Exercise exactly 50,000,000 combined file bytes and one extra byte with and without Content-Length. | Valid boundary admitted with normal multipart overhead. Excess count rejected, excess bytes return 413. |
| 05 | Add three distinct images. Rotate one, reorder via drag and move buttons, remove another, add a new one and convert. | One PDF, one page per remaining image in chosen order. Rotations remain attached to the right files. |
| 06 | Apply four quarter turns, rotate EXIF-oriented photos and include transparent PNG. | Four rotations restore original view. EXIF applied once. Transparency becomes white. |
| 07 | Compare Original, A4 and Letter across Auto, Portrait and Landscape with each margin. | Correct dimensions, centered image, equal requested inset, no stretching or clipping. Auto follows each page. |
| 08 | Render a PDF containing vector text and images, rotated pages and cropped pages. Compare JPG/PNG and both quality levels. | Full visible pages rendered in correct orientation. Standard 150 DPI and High 300 DPI, allowing pixel rounding. |
| 09 | Select page 3 only, then 1,3-5 and overlapping ranges. Inspect headers and ZIP entries. | One direct image or one ZIP, stable numbered names, no duplicates and original order. |
| 10 | Choose All on a 101-page PDF, a valid 100-page subset and 5 pages of a 200-page PDF. | All above cap rejected. Valid subsets work within other resource limits. No silent truncation. |
| 11 | Submit zero, reversed, out-of-bounds and huge ranges, bad rotations, duplicate scalars or wrong-mode fields. | Safe validation failure without unbounded expansion or partial output. |
| 12 | Try encrypted, corrupt, spoofed and multi-frame files. Bypass browser validation. | Unsupported input rejected or job fails safely. No download or internal exception disclosure. |
| 13 | Submit disallowed Origin, malformed multipart, traversal filenames, HTML and command-like names. | Cross-origin POST rejected, malformed upload cleaned, names inert in HTML, filesystem, ZIP and subprocess arguments. |
| 14 | Exceed per-page pixels, total pixels, output budget and processing deadline separately. | Bounded failure, child stopped on timeout, partial artifacts removed and next job runs. |
| 15 | Fill waiting/upload slots, submit simultaneous requests and disconnect one uploader. | No over-admission. Full queue returns 503. Slots recover, outputs stay isolated. |
| 16 | Request unknown, unfinished, failed and expired results. Expire a result during a download. | Unavailable downloads return 404. Existing transfer finishes before deletion. New access denied at expiry. |
| 17 | Check queue, completion and failure paths. Interrupt a status request. | Clear status, no duplicate upload, bounded retry and no continued checks after terminal state. |
| 18 | On narrow phone and desktop, scroll many thumbnails, switch keyboard focus and reorder without dragging. | Visible focus, usable touch controls, bounded previews and no horizontal page overflow. Capture screenshots. |
| 19 | Measure peak memory, temporary disk and elapsed time for large valid inputs at both DPI settings. | Record limits and measured results, verify sequential processing and cleanup. Flag unacceptable capacity before rollout. |
