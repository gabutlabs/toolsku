# Repository Guidelines

## Project Structure

This Python package uses a `src` layout: code belongs in `src/toolsku/`, and the current entry point is `main()` in `src/toolsku/__init__.py`. The planned stack is FastAPI, Jinja, Bootstrap, and plain JavaScript. Put templates in `views/`, Bootstrap files in `assets/bootstrap/`, scripts in `assets/js/`, and tests in `tests/` named `test_*.py`.

## Development Commands

- `uv sync` installs the project environment from the lockfile.
- `uv run python -c "from toolsku import main; main()"` runs the current entry point.
- `uv build` creates package distributions.
- `uv run pytest` runs the test suite once pytest and tests have been added. There are no test files in the current source tree.

## Style and Naming

Use four spaces, type hints for public functions, `snake_case` for functions and modules, and `CapWords` for classes. Prefer readable names and explicit control flow. No formatter or linter has been identified; follow standard Python style.

## Testing

No test suite is present yet. Add focused tests under `tests/` with names such as `test_parses_input`; cover normal behavior and relevant edge cases. No coverage threshold is established.

## Commits and Pull Requests

There is no commit history or established convention. Use a short imperative subject (for example, `Add input validation`). PRs should explain the change and reason, list checks run, and link a related issue when relevant. Include screenshots for visual changes.

## Contributor and Agent Practices

Do not read files matched by `.gitignore` or non-example configuration files such as `.env`, YAML, TOML, or INI. Example configurations such as `.env.example` may be read.

For backend work, prioritize correct, readable logic and use `ponytail` to keep changes small and complete. Follow `fastapi` guidance for FastAPI endpoints. Use reusable functions where useful; watch for N+1 queries, mapping bottlenecks, race conditions, and performance.

For security-sensitive work, research official OWASP and framework guidance and record sources and mitigations in the plan. Validate untrusted input server-side; enable Jinja HTML autoescape and do not mark untrusted values safe. Use context-appropriate output encoding and parameterized SQL; allowlist dynamic SQL identifiers and sort directions. Protect cookie/session-authenticated state changes from CSRF; never mutate state through `GET`. See [Jinja autoescape](https://jinja.palletsprojects.com/en/stable/api/), [OWASP XSS](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html), [SQL injection](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html), [CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), and [ASVS](https://asvs.owasp.org/).

For JavaScript, CSS, Bootstrap, or Tailwind work, apply `antislop` to visual and interaction decisions. Use plain JavaScript unless a framework is requested. In Vue or React, give each reusable component one responsibility. In brainstorming, correct inaccurate assumptions with reasons and offer a practical recommendation.

<!-- antislop:start -->
## antislop

For UI, copy, accessibility, and responsive layout work, read the installed antislop core and the relevant skill files:

- Core: `/Users/madina/.codex/plugins/cache/anti-slop/antislop/3.2.20/antislop.md`
- UI: `/Users/madina/.codex/plugins/cache/anti-slop/antislop/3.2.20/skills/antislop-ui/SKILL.md`
- Copy: `/Users/madina/.codex/plugins/cache/anti-slop/antislop/3.2.20/skills/antislop-copywriting/SKILL.md`
- Accessibility: `/Users/madina/.codex/plugins/cache/anti-slop/antislop/3.2.20/skills/antislop-human/SKILL.md`
- Responsive layout: `/Users/madina/.codex/plugins/cache/anti-slop/antislop/3.2.20/skills/antislop-layoutmobile/SKILL.md`

Resolve antislop's usage mode and visual direction before UI work, then run its Delivery Gate before delivery.
<!-- antislop:end -->

### Task workflow

1. Write all repository and task documentation in English. Clarify requirements before drafting the plan. For each Jira task, create `docs/tasks/{jira-key}/plan.md` and `test-case.md`. The plan records the story, fields, acceptance criteria, security guidance when relevant, and small reviewable implementation points. Test cases state expected results. Add `payload.json` when reusable manual-test payloads are needed.
2. Add `api-doc.md` when creating an API or changing an API contract, including its method, path, parameters, request payload, or response payload. Document each affected endpoint with parameters, headers/authentication, example `curl` commands, request and response examples, and expected status codes. Never include real secrets.
3. Finish and obtain explicit approval for every required task document before writing implementation code. Do not begin coding while any required document is unapproved. If a later discovery changes the approved scope or contract, update the affected documents and get approval before continuing.
4. After document approval, implement one small plan point at a time. Run the agreed checks, present that point's result for review, then stop. Continue only after the user explicitly approves the completed point; repeat this gate for every point.
5. For security-sensitive changes, include relevant security cases, such as XSS output remaining inert, SQL injection strings remaining data, and CSRF rejection when applicable.
