# TLS-10 | Point 2 UI review and scoped Anti-Slop delivery gate

Status: Implemented and verified locally; ready for maintainer review.

## Direction

During mode selected by the maintainer. The pinned Anti-Slop 3.2.20 directory was absent; the installed 4.1.10 core and matching UI, copywriting, human and responsive skills were used. The project AGENTS.md pointer was not changed.

Existing Toolsku PDF form for people preparing uploads, using its current calm, green, practical visual language: ENERGY 1 / RHYTHM 2 / MOTION 1. Reuse the existing Custom card and Bootstrap controls, with one labelled size input and one labelled native unit selector. At <=480 px the existing two-column PDF target grid reflows to a single column to prevent squeezed controls. No new colors, assets, animations, framework or unrelated redesign.

## Implementation

- MB remains the default. The unit choice changes the submitted field name, hint and placeholder; switching units clears the old value and errors to prevent silent conversion. Presets and busy/reset states disable both custom controls.
- Validation uses whole digits; KB is limited to 1–50,000. The API is authoritative and verifies actual output bytes.
- A KB result displays decimal KB to three fractional digits at most (1 byte precision), rather than rounding down a near-limit result. Unreachable limits show the existing failure panel and no visible download.

## Verification

Ran a separate loopback FastAPI test server and headless Chrome with Playwright, with one synthetic raster PDF. No company files, production requests or external upload.

| Scenario | Observed result |
|---|---|
| 300 KB target | 1,701,697 bytes input; 199,375 output bytes; UI showed 199.375 KB; HTTP 200 download; actual downloaded byte count matched response; qpdf --check passed, 1 page |
| 1 KB target | 48,401 bytes smallest output; failed, message rounded up to 49 KB, no visible download or URL; direct download HTTP 404 |
| Custom 3 MB | 1,701,697 bytes, completed |
| 1 MB preset | 933,542 bytes, completed |
| 2 MB preset | 1,701,697 bytes, completed |
| Recommended | 933,542 bytes, completed, no target |
| Unit switch/reset/presets | Both directions cleared input; FormData contained only the selected custom size field or neither; queued API target matched selection; default reset MB |
| Invalid 0 / 50,001 KB | Inline validation and aria-invalid; valid input cleared error |
| Keyboard | Custom focuses size, Tab focuses unit with visible outline; native selector and labels work |
| Layout | 320, 375, 600, 601, 768, 1100 CSS px: document scroll width matched viewport; size and unit >=44 px each, font 16 px; simulated 200% CSS zoom at desktop had no horizontal overflow |
| Console / file | No uncaught page errors; upload removal and retry/reset verified |
| Regression | `node --check src/toolsku/assets/js/app.js`, `uv run --no-sync python -m unittest discover -s tests -q` (64/64 passed), `git diff --check` passed |

Screenshots: [desktop](screenshots/desktop.png), [mobile](screenshots/mobile.png), [completed](screenshots/result.png), [failed](screenshots/failure.png). All use the synthetic file.

## Scoped delivery gate

| Applicable rule | Status / evidence |
|---|---|
| R-02, R-15, R-16, R-36, R-38 (copy) | PASS: specific unit labels, numeric range and real measured result; no new claims, fictitious testimonials, generic CTAs or em dashes in changed UI copy. |
| R-03, R-05, R-35 (layout/mobility) | PASS: inspected desktop and narrow screenshots, six widths without horizontal scroll; one-column target reflow on small screens; 44 px controls with 8 px gap; simulated 200% zoom. |
| R-23, R-24, R-33, R-37, R-40 | PASS: existing visual direction and static routes retained; no new assets or external scripts; edits live in the real source files; no new media or performance claims. |
| R-25 (text and component contrast) | PASS: installed checker reports label/selected surface 13.78:1, field text/white 14.77:1, hint 6.79:1, error 6.54:1; input/selector border on white 3.37:1, on selected card 3.14:1, focus ring on selected card 4.49:1 (non-text threshold 3:1). |
| R-26, R-27, R-32, R-35, R-39 (interaction/states/semantics) | PASS: native labelled input/select, keyboard focus, pointer/disabled/active styles, aria-invalid and alert error, preserved upload/queue/result/failure states; actual successful download and impossible-target flow; existing reduced-motion CSS retained. |
| Purpose-Gate, Liveliness, C-1 to C-5 | PASS for bounded edit: accent, typography, spacing rhythm, selector and focal action follow existing design; each changed element exists to make the exact size choice understandable. No decorative feature or added asset. |

Untouched blocks outside the bounded edit (navigation redesign, new media, testimonials, theme toggles, full-site audit): N/A. Physical mobile keyboard behavior, screen-reader session and real-user Web Vitals were not measured; responsive browser verification is not a full accessibility certification. No commit, push or deployment performed.

## Point 3 | PDF asset cache regression

PASS for T15 and the affected interaction checks (R-32, R-35, R-39). Headless Chrome loaded the previous page and cacheable assets from a loopback server, then reloaded normally at the same URL with the current FastAPI-rendered page. At 1100 px and 375 px both requests used `?v=tls-10`. Desktop clicks and emulated mobile taps selected 1 MB, 2 MB, Custom and Recommended in order. Custom enabled both fields and submitted only `custom_size_kb=300` in FormData. Recommended disabled both and omitted custom values. ArrowRight selected 1 MB. No uncaught page errors or horizontal overflow. No layout or API changes.

All 64 unittest cases, JavaScript syntax and diff checks passed. The asset version is manual. Bump it when the PDF template needs new CSS or JavaScript. Production caching and physical devices were not tested.
