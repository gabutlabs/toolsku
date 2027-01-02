# TLS-9 — Toolsku continuous integration

**Awaiting the maintainer's approval** of this plan and [test cases](test-case.md). Planning only. Baseline `dbf5c634ed958ff1f6ea44be0fb6db0496ba68ac` on `tls-9-ci-cd-configuration`.

## Story and scope

As maintainer, I want evidence that a proposed change and the commit that actually lands on main both build and pass the full suite. Continuous integration (CI) gives that evidence for one Git revision. A pull request checks a proposed merge. The final commit can differ, particularly after a squash, so it needs its own check.

Continuous delivery (CD) uses that evidence to decide whether a revision is eligible for release. A green check never authorizes deployment by itself. The maintainer will configure Dagu separately in a coordinator-led tutorial. This task proposes only `.github/workflows/ci.yaml`. No application, dependency, API, repository settings, container publishing or deployment changes. No API document or reusable request payload is needed.

## Workflow fields and acceptance criteria

| Field | Required behavior |
| --- | --- |
| Identity | Workflow `Toolsku CI`, one unconditional job `verify`, display name `Verify package`. Keep names stable for review. |
| Events | `pull_request` targeting `main` on opened, synchronize and reopened, plus `push` to `main`. No path exclusions, tags, feature pushes, manual inputs or privileged PR triggers. |
| Revision | Checkout the event revision with credentials persistence disabled. Require `git rev-parse HEAD` to equal `GITHUB_SHA`. Record event, ref, full SHA, run ID and attempt. PRs use the merge revision. Main pushes use the pushed commit. |
| Execution | Fresh GitHub-hosted `ubuntu-24.04` runner, 20-minute job limit and 10-minute test step limit. No service containers, shared cache or self-hosted runner. |
| Authority | Workflow permissions limited to `contents: read`. No write scopes, OIDC, environment, production secrets, deployment keys or Dagu access. |
| Success | Revision, tool checks, locked install, package build, wheel smoke check and full tests all pass. Report counts and versions. No publication or retained build artifacts. |
| Failure | Stop on any required error, timeout, empty discovery, skip or unexpected test outcome. No error masking. Cancellation, missing runs and skipped jobs never qualify for release. |

## Review points

After ACC on both documents, implement one point at a time. Run the listed checks, present the diff and evidence, then stop for explicit ACC on each point. Keep intermediate drafts local. Scope or contract changes require revised documents and renewed ACC. Hosted runs and remote actions need separate authorization.

### 1. Define the trigger, checkout and runner

Add the workflow boundary above. Verify upstream release provenance and pin `actions/checkout` and `astral-sh/setup-uv` to full upstream commit SHAs with version comments. Disable uv caching. Pin the uv binary separately, starting with Dockerfile version `0.12.19`. Verify the release checksum against trusted upstream metadata and enforce it during setup. Confirm availability and supported inputs before implementation.

Read `.python-version` (3.14), require a compatible exact CPython 3.14 patch selected and recorded during review, and install it with `uv python install`. Set `UV_PYTHON` to that patch for subsequent steps. Check the actual versions. The project requires Python >=3.14 and the lock uses revision 5. Verify the selected uv reads it. Stop for review on incompatibility.

Install `ghostscript qpdf webp imagemagick` via signed Ubuntu repositories using `sudo apt-get update` and `sudo apt-get install -y --no-install-recommends`. Restrict sudo to package setup. Verify `gs --version`, `qpdf --version`, `cwebp -version` and `magick -version` or ImageMagick's `convert -version`. These match the Dockerfile and compression and conversion services. Six tests conditionally skip without gs or qpdf. Report OS tool versions because runner images and apt packages can change.

**Check** T01–T03 by static review and isolated tool probes. Record any hosted behavior still pending.

### 2. Build and verify the installed package

Run from a clean checkout with strict shell error handling. Use `uv sync --locked --no-dev --no-install-project` for the locked dependency environment. Reject stale metadata without updating the lock. The PEP 517 backend `uv_build>=0.13.0,<0.14.0` is separate from the uv CLI and absent from the application lock. Verify an available compatible backend release and its distribution hashes before selecting it. Write the reviewed exact constraint and hashes to a runner temporary file from fixed workflow text.

1. Run `uv build --build-constraint "$RUNNER_TEMP/build-constraints.txt" --require-hashes --out-dir "$RUNNER_TEMP/dist"`. Require one nonempty Toolsku sdist and one wheel built from it.
2. Install that wheel with `uv pip install --python .venv/bin/python --no-deps "$RUNNER_TEMP"/dist/*.whl`. Run `uv pip check --python .venv/bin/python`. Avoid another sync that could replace the wheel.
3. Outside the checkout, use the absolute virtual environment interpreter with `-I` to import `toolsku.web:app` via Python and request `/` and `/assets/js/app.js` using FastAPI TestClient. Require successful HTML and JavaScript responses from the installed package. Confirm tracked files including `uv.lock` remain unchanged.

**Check** T04–T06 on disposable copies. This checks Python packaging, without claiming Docker parity or byte-identical output.

### 3. Enforce complete test execution

Use the installed wheel from point 2. Baseline discovery is `.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v`. There are 12 tracked test modules and no declared pytest dependency. In the workflow run discovery once through an inline Python wrapper using `unittest.defaultTestLoader.discover` and `TextTestRunner(verbosity=2)`. Fail unless the discovered count is positive, all discovered tests ran, `result.wasSuccessful()` is true and skipped and expected-failure lists are empty. Print counts and skip reasons. The CLI alone can return success with skips. Keep synthetic test files local to the disposable runner. Check tracked-file cleanliness again.

**Check** T07–T10 locally and review T11–T12 as synthetic decisions. Confirm the completed workflow on authorized hosted events before claiming hosted acceptance.

## Security and references

Treat PR code, tests and build hooks as untrusted. Never interpolate PR metadata into shell code, dump environment or event payloads, or upload logs containing file contents. Review workflow and pin changes before merge. Keep privileged release infrastructure separate. Use generated PDFs and images only.

- [GitHub event semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) and [secure use](https://docs.github.com/en/actions/reference/security/secure-use) guide checkout, token permissions and pinning.
- [Astral GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/), [locking](https://docs.astral.sh/uv/concepts/projects/sync/) and [build constraints](https://docs.astral.sh/uv/concepts/projects/build/) guide tool installation and build integrity.
- [OWASP CI/CD security](https://cheatsheetseries.owasp.org/cheatsheets/CI_CD_Security_Cheat_Sheet.html) guides isolation, dependency review and credential boundaries.

## Future Dagu tutorial contract only

1. The maintainer selects a full main commit SHA S. From trusted GitHub metadata verify the canonical repository, approved workflow ID and path, event `push`, branch `main` (ref `refs/heads/main`), `head_sha == S`, completed status and success conclusion. Require successful `verify` and all required steps in the latest applicable attempt. Record run ID and attempt. Reject ambiguous, missing, stale or inaccessible evidence and every PR run.
2. Serialize releases, recheck the gate and current main SHA before proceeding. If main advanced, stop and qualify the new SHA separately. With explicit release approval, check out S detached and verify HEAD equals S. Never pull a moving branch or use a floating image tag. Bind any future image digest to S and record the previous known-good digest and configuration. CI here produces no deployable image.
3. Preserve persistent volumes. Require a bounded readiness check and a synthetic file submission, status and valid download before declaring success. On failure halt promotion, use the authorized rollback procedure to restore the previous digest and configuration, then repeat health and functional checks. Escalate failed recovery. Rehearse separately before enabling releases.
