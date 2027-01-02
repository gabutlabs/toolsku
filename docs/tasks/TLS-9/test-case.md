# TLS-9 — CI acceptance tests

Planned checks only. See the [plan](plan.md) for approval points. Use a disposable clean copy, generated small images and PDFs, and temporary directories for negative fixtures. Never change the real lockfile, system tools or branch for failure injection. Record commit, tool versions, exit status and test totals. For authorized hosted checks add run ID, attempt and step conclusions. Distinguish simulated decisions from observed runs.

## Point 1 — Workflow boundary

| ID | Exercise | Expected result |
| --- | --- | --- |
| T01 | Review parsed workflow events against PR open, update and reopen targeting main, main push including docs-only, other base, feature push and tag. Compare checkout with event SHA and simulate a mismatch. | Only the first three PR actions and main pushes qualify. PR merge SHA and pushed main SHA are recorded separately. Mismatch fails before build. |
| T02 | Inspect permissions, action origins, full pins, checksum enforcement, cache, checkout and shell inputs. Substitute an incorrect uv checksum in a disposable setup test. | Read-only contents, no persisted credentials, secret references, PR text execution, privileged trigger or shared cache. Integrity mismatch stops setup before use. |
| T03 | Probe Python, uv and all four CLI families. Simulate missing gs, qpdf, cwebp and both ImageMagick commands individually using a restricted test PATH. Exercise convert-only fallback. | Approved versions and valid tools pass. Each missing family fails before tests. Genuine ImageMagick convert alone satisfies the fallback. |

## Point 2 — Lock and distribution

| ID | Exercise | Expected result |
| --- | --- | --- |
| T04 | Sync twice from fresh environments with the same lock. In a disposable copy change a dependency requirement without refreshing the lock. | Both clean installs resolve the same locked versions on the same platform. Stale input fails without rewriting the lock or running later steps. |
| T05 | Build with reviewed constraints. Repeat with a wrong backend hash, then simulate missing or duplicate output. | Valid build produces one sdist and one wheel. Bad integrity or output count fails. No registry upload. |
| T06 | Install wheel without dependency resolution and run dependency and isolated TestClient checks outside the source directory. Repeat with a synthetic package missing a required asset. | Import comes from the installed wheel. Home and script return 200 with correct content types and nonempty bodies. Missing assets or broken dependencies fail. |

## Point 3 — Test outcome and side effects

| ID | Exercise | Expected result |
| --- | --- | --- |
| T07 | Discover all test modules against the installed wheel. Include compression, conversion, watermark, routes, shared helpers and jobs. Inspect the six CLI-dependent cases. | Positive count, all discovered tests run, zero failures, errors, skips or expected/unexpected outcomes. CLI-dependent cases actually execute. |
| T08 | Run the wrapper against separate synthetic suites with an assertion failure, import error, skipped test, expected failure, unexpected success and empty directory. | Each returns nonzero with an identifiable reason, including a skipped test that plain unittest would accept. |
| T09 | Review 20-minute job and 10-minute test limits. Simulate timeout, cancellation, skipped job and missing run using synthetic run records. | No successful gate for any case. No fallback deploy or error suppression. Confirm actual timeout behavior only in an authorized hosted trial. |
| T10 | Inspect steps and sanitized logs on pass and failure. Compare tracked files before and after a clean run and inspect temporary outputs. | No tracked edits, credentials, user files, cache sharing, artifact uploads, publication, repository writes, external callbacks or deployment. Only setup downloads and normal CI reporting are expected. |

## Future handoff — Tabletop checks only

- **T11** Use synthetic main SHAs A and B. A successful approved main push run for A with every required step successful and main still at A makes only A eligible for manual approval. Reject PR success, wrong repository or workflow, B with only A tested, an older green attempt followed by failure, missing evidence and main moving during approval. Never substitute B.
- **T12** Walk through a healthy homepage with a failed synthetic download or readiness timeout. Promotion stops. Verify the recovery decision preserves volumes, restores the approved previous image and configuration, repeats both checks and escalates if recovery fails. No live Dagu call or rollback.
