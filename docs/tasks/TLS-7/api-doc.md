# TLS-7 · Convert files API

Revision 1 · Proposed. Set BASE_URL to the Toolsku origin without a trailing slash. All routes are public. Treat the unpredictable job ID as private. No cookies or credentials required. Use HTTPS outside local development. No-store for job responses. Use a matching Origin when present. No body for GET.

## GET /convert

Returns 200 text/html with the shared picker and conversion controls. No parameters.

```sh
curl -i "$BASE_URL/convert"
```

Example HTML fragment: `<h1>Convert files</h1>`.

## POST /api/convert-jobs

Use multipart/form-data with a boundary. Let the client construct Content-Type. Submit one PDF or repeat files for images in final order. No mode field. Combined file bytes ≤ 50,000,000. Reject unknown, incompatible or duplicate scalar fields.

| Field | Type and default | Meaning |
|---|---|---|
| files | Required file parts | 1 PDF or 1–30 JPG/JPEG, PNG or WebP files |
| rotations | Image-only JSON array encoded as text, all zeros if absent | One integer per file in upload order, clockwise 0, 90, 180 or 270 |
| page_size | Image-only, original | original, a4, letter |
| orientation | Image-only, auto | auto, portrait, landscape |
| margin | Image-only, none | none, small, large |
| pages | PDF-only, all | all or comma-separated positive 1-based pages and inclusive ranges. Reject reversed ranges and out-of-bounds numbers. Deduplicate and sort, cap at 100 unique pages before expansion of large ranges. |
| format | PDF-only, jpg | jpg, png |
| quality | PDF-only, standard | standard (150 DPI), high (300 DPI) |

Example requests with synthetic local files:

```sh
curl -i "$BASE_URL/api/convert-jobs" -H "Origin: $BASE_URL" \
  -F 'files=@front.jpg' -F 'files=@back.png' -F 'rotations=[0,90]' \
  -F 'page_size=a4' -F 'orientation=auto' -F 'margin=small'
curl -i "$BASE_URL/api/convert-jobs" -H "Origin: $BASE_URL" \
  -F 'files=@sample.pdf' -F 'pages=1,3-5' -F 'format=png' -F 'quality=high'
```

202 application/json example for either direction. Each submission gets its own ID.

```json
{"id":"15bd9478-b3d3-42a7-8f1a-1d258745cb50","status":"queued","message":"Waiting in the queue."}
```

400 malformed multipart or length, 403 disallowed Origin, 413 size limit, 415 unsupported format, 422 invalid combination or options, 503 queue full. Errors use application/json, for example:

```json
{"detail":"Choose one PDF or up to 30 images."}
```

Validation requiring decoding, page counts or actual resource use occurs in the worker after admission. A 202 response does not guarantee successful conversion.

## GET /api/convert-jobs/{job_id}

Path parameter job_id is the returned UUID. Read-only. 200 application/json with queued, processing, completed or failed. Stop checking on completed, failed or 404 (unknown or expired). Do not reveal source paths or decoder errors.

```sh
JOB_ID=15bd9478-b3d3-42a7-8f1a-1d258745cb50
curl -i "$BASE_URL/api/convert-jobs/$JOB_ID"
```

```json
{"id":"15bd9478-b3d3-42a7-8f1a-1d258745cb50","status":"completed","message":"Your file is ready."}
```

```json
{"id":"15bd9478-b3d3-42a7-8f1a-1d258745cb50","status":"failed","message":"Choose up to 100 pages."}
```

## GET /api/convert-jobs/{job_id}/download

Same path parameter. Only a completed, unexpired job returns 200 with binary bytes and Content-Disposition attachment. Otherwise return 404 with `{"detail":"Converted file unavailable."}`. No regeneration.

```sh
curl --fail --show-error -OJ "$BASE_URL/api/convert-jobs/$JOB_ID/download"
```

Example for the PDF request above:

```http
HTTP/1.1 200 OK
Content-Type: application/zip
Content-Disposition: attachment; filename="pages.zip"
Cache-Control: no-store

<binary ZIP containing page-0001.png, page-0003.png, page-0004.png, page-0005.png>
```

Image input returns application/pdf as converted.pdf. A single selected page returns image/jpeg or image/png as page-0003.jpg or page-0003.png for page 3. Use at least four digits. Multiple pages use application/zip with one generated filename per original page. Results expire 15 minutes after completion.
