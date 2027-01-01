from unittest import TestCase

from fastapi.testclient import TestClient

from toolsku.web import app


PAGES = {"/": "home", "/pdf": "pdf_compressor", "/images": "image_compressor",
         "/convert": "convert", "/watermark": "watermark"}
JOBS = {
    "/api/jobs": ("create_job", "get_job", "download_job"),
    "/api/image-jobs": ("create_image_job", "get_image_job", "download_image_job"),
    "/api/watermark-jobs": ("submit", "status", "download"),
    "/api/convert-jobs": ("submit", "status", "download"),
}


class RouteTests(TestCase):
    def test_route_inventory_and_openapi(self):
        expected = [("GET", path, name) for path, name in PAGES.items()]
        for base, (create, status, download) in JOBS.items():
            expected.extend([
                ("POST", base, create),
                ("GET", base + "/{job_id}", status),
                ("GET", base + "/{job_id}/download", download),
            ])

        # Included routers may be represented lazily by FastAPI.
        actual = []
        for route in app.routes:
            routes = route.effective_route_contexts() if hasattr(route, "effective_route_contexts") else [route]
            for endpoint in routes:
                if getattr(endpoint, "include_in_schema", False):
                    actual.extend((method, endpoint.path, endpoint.name) for method in endpoint.methods)
        self.assertCountEqual(actual, expected)

        paths = app.openapi()["paths"]
        self.assertEqual(set(paths), {path for _, path, _ in expected})
        for method, path, name in expected:
            with self.subTest(path=path):
                op = paths[path][method.lower()]
                slug = path.translate(str.maketrans("/-{}", "____"))
                self.assertEqual(op["operationId"], f"{name}{slug}_{method.lower()}")
                params = op.get("parameters", [])
                self.assertEqual([(p["name"], p["in"], p["required"], p["schema"]["type"])
                                  for p in params],
                                 [("job_id", "path", True, "string")] if "{job_id}" in path else [])
                success = "202" if method == "POST" else "200"
                codes = {success}
                if path not in PAGES and path not in ("/api/watermark-jobs", "/api/convert-jobs"):
                    codes.add("422")
                self.assertEqual(set(op["responses"]), codes)
                # Download handlers actually return attachments, tested separately.
                media = "text/html" if path in PAGES else "application/json"
                content = op["responses"][success]["content"]
                self.assertEqual(set(content), {media})
                schema = content[media]["schema"]
                if path in PAGES:
                    self.assertEqual(schema, {"type": "string"})
                elif path.endswith("/download") or path.startswith(("/api/watermark-jobs", "/api/convert-jobs")):
                    self.assertEqual(schema, {})
                else:
                    self.assertEqual(schema["type"], "object")
                    self.assertTrue(schema["additionalProperties"])

    def test_multipart_defaults(self):
        spec = app.openapi()
        for base, unit in (("/api/jobs", "mb"), ("/api/image-jobs", "kb")):
            body = spec["paths"][base]["post"]["requestBody"]
            self.assertTrue(body["required"])
            ref = body["content"]["multipart/form-data"]["schema"]["$ref"]
            schema = spec["components"]["schemas"][ref.split("/")[-1]]
            self.assertEqual(schema["required"], ["file"])
            expected = {"file": None, "size_option": "recommended", "custom_size_" + unit: None}
            if unit == "kb":
                expected["output_format"] = "source"
            else:
                expected["custom_size_kb"] = None
            self.assertEqual({k: v.get("default") for k, v in schema["properties"].items()}, expected)
        self.assertNotIn("requestBody", spec["paths"]["/api/watermark-jobs"]["post"])

    def test_pages_assets_and_unsupported_methods(self):
        client = TestClient(app)
        home = client.get("/")
        for path in PAGES:
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.headers["content-type"].startswith("text/html"))
            if path != "/":
                self.assertIn(f'href="{path}"', home.text)
        self.assertEqual(client.get("/watermark").headers["cache-control"], "no-store")
        for path, mime in [
            ("bootstrap/css/bootstrap.min.css", "text/css"), ("css/app.css", "text/css"),
            ("js/app.js", "javascript"), ("js/images.js", "javascript"),
            ("js/watermark.js", "javascript"), ("fonts/aileron.ttf", "font/ttf"),
            ("pdfjs/pdf.worker.min.mjs", "javascript"),
        ]:
            url = app.url_path_for("assets", path=path)
            self.assertEqual(url, "/assets/" + path)
            response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(mime, response.headers["content-type"])
        for base in JOBS:
            self.assertEqual(client.get(base).status_code, 405)
