# TLS-10 | PDF compression API

Status: Proposed for review.

The change is additive to the existing anonymous PDF job endpoints. Base URL in examples: http://localhost:8000. Authentication: none in the existing application. Do not embed credentials. Preserve multipart upload, private job storage and existing download rules.

## POST /api/jobs

Content-Type: multipart/form-data (curl sets the boundary).

| Field | Type | Required | Description |
|---|---|---|---|
| file | binary | yes | PDF, up to 50,000,000 bytes |
| size_option | string | no | recommended (default), 1, 2, custom |
| custom_size_mb | string | conditional | Existing positive whole-number MB, when custom and KB not provided |
| custom_size_kb | string | conditional | New whole ASCII-digit KB, 1–50,000 inclusive, when custom and MB not provided |

Custom requires exactly one nonempty size field; both nonempty or neither is invalid. Non-custom modes ignore both fields. MB input continues to use 1,000,000 bytes per MB; KB uses 1,000 bytes per KB.

```sh
curl -sS -F 'file=@sample.pdf;type=application/pdf' \
  -F 'size_option=custom' -F 'custom_size_kb=300' \
  http://localhost:8000/api/jobs
curl -sS -F 'file=@sample.pdf;type=application/pdf' \
  -F 'size_option=custom' -F 'custom_size_mb=3' \
  http://localhost:8000/api/jobs
```

202 sample (dummy job ID):
```json
{"id":"0123456789abcdef0123456789abcdef","status":"queued","filename":"sample.pdf","kind":"pdf","original_size":1250000,"output_size":null,"target_mb":null,"target_kb":300,"target_met":null,"output_format":"pdf","message":"Waiting in the queue.","download_url":null}
```

422: invalid target, both custom fields supplied, missing file. Example: `{"detail":"Choose exactly one custom size in KB or MB."}`. KB range error: `{"detail":"Choose a size limit from 1 to 50,000 KB."}`. Malformed KB: `{"detail":"Enter a whole-number target in KB."}`. Retain existing MB validation where compatible. Existing 413: oversized upload, 415: invalid file, 503: queue full. A valid request that cannot meet the size is admitted (202), then fails asynchronously.

## GET /api/jobs/{job_id}

Path parameter: job_id, the opaque string from submission. No request body or special headers.

```sh
curl -sS http://localhost:8000/api/jobs/0123456789abcdef0123456789abcdef
```

200 completed example:
```json
{"id":"0123456789abcdef0123456789abcdef","status":"completed","filename":"sample.pdf","kind":"pdf","original_size":1250000,"output_size":299999,"target_mb":null,"target_kb":300,"target_met":true,"output_format":"pdf","message":"Your PDF meets the selected size target.","download_url":"/api/jobs/0123456789abcdef0123456789abcdef/download"}
```

200 missed-target example (no downloadable file):
```json
{"id":"0123456789abcdef0123456789abcdef","status":"failed","filename":"sample.pdf","kind":"pdf","original_size":1250000,"output_size":300001,"target_mb":null,"target_kb":300,"target_met":false,"output_format":"pdf","message":"We couldn't reduce this PDF to 300 KB or less. The smallest result was 301 KB. Try a larger target.","download_url":null}
```

200 also for queued/processing or other failed status with existing shape. 404 if job absent or wrong kind. The existing `target_mb` and `target_kb` keys remain present; both null for Recommended, only one non-null for targeted jobs. Actual output size is measured in bytes.

## GET /api/jobs/{job_id}/download

Path parameter: job_id. No body or special headers.

```sh
curl -fsS -o compressed-sample.pdf \
  http://localhost:8000/api/jobs/0123456789abcdef0123456789abcdef/download
wc -c < compressed-sample.pdf
```

200: PDF binary; Content-Type application/pdf; attachment Content-Disposition; X-Content-Type-Options nosniff. For the example 300 KB job, actual bytes must be <=300000. 404 if absent, not completed, wrong kind or unavailable; a missed target is never downloadable. No changes to image or watermark endpoints.
