# TLS-4 watermark editor review

Scope covers the tools list change and the watermark editor. Reviewed in Chrome with Playwright using synthetic files. The mobile check uses a narrow viewport on desktop hardware. See [desktop](screenshots/desktop.png) and [mobile](screenshots/mobile.png).

## Browser checks

- T12 PASS. Navigated from the tools list, used the skip link and keyboard position controls, switched file and mark type, changed all three sliders, color, page scope, page number and repetition. No POST before submission. The latest page won after rapid navigation. No uncaught browser errors on the successful run.
- T13 PASS. Downloaded a five-page PDF with DRAFT at 44% width, 52% opacity and −27 degrees. Pages 1 and 3–5 carried the overlay. Page 2 retained its exact content stream. Original text matched after trimming trailing whitespace. The PNG download retained 640 × 420 pixels with repeated logo marks. Forced PDF preview failure still allowed generation. A fake PNG produced the expected 415, then a valid file succeeded in the same editor.
- T14 PASS. Ran both compression tools alongside watermark submission and downloaded compressed-sample.pdf and compressed-sample.png.
- Automated suite PASS. 31 tests and 121 subtests. One Starlette warning about the TestClient HTTP transport. Both custom JavaScript modules passed node --check.

## Hard gate

- R-02 PASS. English UI strings use sentence punctuation without em dashes.
- R-03 PASS. Document width matched viewport width at 320, 360, 390, 600, 768, 781, 1024 and 1360 pixels. Rechecked at 320 with 200% root text size after stacking the slider tracks.
- R-17 PASS. File size and retention figures come from the upload and job limits.
- R-18 PASS. No testimonials or avatars.
- R-23 PASS. The existing brand and navigation serve the approved tool. The stamp denotes watermarking. Screenshots use an explicitly labeled sample.
- R-24 PASS. The new entry, All tools and brand links reached their pages.
- R-25 PASS. Muted text on canvas measures 6.62 to 1. White on brand green measures 6.71 to 1. Control borders on white measure 3.74 to 1.
- R-26 PASS. File selection, all nine anchors, page controls, text, logo, repeat, color, sliders, submit and both downloads were exercised.
- R-27 PASS. File selection, preview loading, preview failure, invalid upload, successful retry and download were exercised.
- R-28 PASS. No FAQ on the tool.
- R-32 PASS. Tab and Enter operate the skip link. Arrow keys move radio selection. Focus styles outline the visible labels.
- R-33 PASS. Template, CSS and modules ship directly with the application.
- R-34 PASS. The editor uses the existing light theme without a switch.
- R-35 PASS. Ran the app on localhost, tested the controls above and recorded both viewport captures.
- R-36 PASS. The privacy note describes the actual upload boundary, cleanup and result window.
- R-37 PASS. The approved Bootstrap/Jinja integration follows Toolsku's existing compressor layout, type and palette.
- R-38 PASS. Real server states provide the messages. Sample document content only appears in testing.
- R-39 PASS. Native inputs and links carry labels. Visible selection shapes, outlines, hover feedback and disabled states distinguish controls.
- R-40 PASS. The stamp has explicit dimensions. The preview stage reserves space while the selected page renders. PDF.js loads only for PDFs.

## Purpose gate

- R-01 PASS. Solid surfaces separate paper and preview background.
- R-04 PASS. The stamp depicts the operation in the tool list and file picker.
- R-06 PASS. Toolsku system type keeps interface labels consistent. Aileron matches server watermark text.
- R-07 PASS. The grid is the nine-position control, with no decorative page pattern.
- R-08 PASS. Chevrons move between pages only.
- R-09 PASS. The page opens directly with its task title.
- R-10 PASS. Opaque panels keep document colors readable.
- R-12 PASS. Only the existing work surface uses a subtle shadow.
- R-13 PASS. No glow effects.
- R-14 PASS. Peer tools use the same list layout to support comparison. The editor gives most space to the document.
- R-19 PASS. Only interaction feedback changes appearance. Reduced motion follows app.css.
- R-22 PASS. The user file supplies the preview. No stock illustration.

## Liveliness

- PASS. ENERGY 1, RHYTHM 2, MOTION 1 chosen before implementation.
- PASS. Restrained green controls and unequal preview and settings columns match the dials.
- PASS. File selection leads the empty state. The document leads the populated state.
- PASS. Spacing separates selection, editing and submission.
- PASS. Dark green emphasizes selected controls and the main action.
- PASS. The stamp and the three-by-three position control tie the interface to the operation.
- PASS. The design direction came from the existing file tools before building the editor.

## Craft and consistency

- C-1 PASS. The split view keeps the result visible during changes.
- C-2 PASS. Submission produced downloadable PDF and image responses.
- C-3 PASS. PDF settings appear only for PDFs. Repeat hides the anchor grid.
- C-4 PASS. Narrow screens stack controls. A failed preview leaves the form usable.
- C-5 PASS. Retention and upload claims reflect the API and lifecycle tests.
- R-05 PASS. The workflow follows selection, editing and download.
- R-11 PASS. Control and work surface radii follow their different sizes.
- R-15 PASS. Choose file, Apply watermark and Download file name their actions.
- R-16 PASS. Copy describes formats, limits and processing directly.
- R-20 PASS. The existing document mark and stamp picker identify Toolsku's file workflow.
- R-21 PASS. The page inherits the light canvas from the other tools.
- R-29 PASS. The interface uses the existing green and neutral palette with red reserved for errors.
- R-30 PASS. Layout follows the repository's file picker and list conventions.
- R-31 PASS. A wide document preview supports placement checks. Short settings rows keep related controls close together.
