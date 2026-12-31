# Make a first change

Start with a clean checkout, Git, Python 3.11, Node.js 24 and Docker Compose. Run the application through Docker. Keep test credentials, volumes and networks separate from institutional resources.

## Prepare dependencies

Run from the repository root in PowerShell. Reuse an existing development environment when available.

```powershell
git status --short
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
npm ci --prefix frontend
```

Review the [configuration catalogue](configuration.md). Use disposable PostgreSQL and Redis instances. Disable outbound messaging and provider access. Verify destinations privately. A Compose project name alone cannot isolate fixed names and ports.

## Create a practice workspace

Follow [database initialization](deployment.md) in an isolated environment. Use an approved synthetic institution fixture and provision the administrator against that active record. Sign in and verify the institution. Use [onboarding](user-guide.md) to create a department, section, room and instructor. Register a second institution with a different working week for isolation tests.

If startup fails before login, inspect schema parity and connection roles. If the section is absent, compare membership and academic filters before changing the fixture.

## Change one workflow

Improve the empty result message in `frontend/src/app/schedule`. Distinguish a successful empty response from a failed request. Add a component test for both states. Check that an earlier institution's rows disappear on switch.

```powershell
npm --prefix frontend run lint
npm --prefix frontend run type-check
npm --prefix frontend test
.venv/Scripts/python -m pytest backend/tests/test_strategy_selector.py -q
```

The Python example targets strategy selection. Choose tests for the changed domain. SQLite cannot verify forced row security. For persistence changes use isolated PostgreSQL and Redis. Include the revision, commands, negative cases and outstanding risks in the pull request.

## Maintain the handbook

Use the tracked locks in `config/docs`. Install the Python documentation lock in a separate environment and run `npm ci --prefix config/docs` for a clean setup. Existing workstations can use binaries in `.doc-tools/node-docs/node_modules/.bin`. Use backend Python with PyYAML for generation and the documentation environment for Zensical. Because `pdoc` attempts runtime imports of backend dependencies, use `griffe` inside the isolated documentation environment for static Python API extraction.

```powershell
python scripts/build_doc_references.py
config/docs/node_modules/.bin/redocly.cmd build-docs --inlineBundle docs/site/docs/generated/contract.json -o docs/site/docs/generated/api.html
python scripts/verify_docs.py
python scripts/tests/test_verify_docs.py
python scripts/validate_diagrams.py
python scripts/test_architecture_validation.py
zensical build --clean -f docs/zensical.toml
```

Review generated differences before publishing. Open `docs/site_build/index.html`. Add new pages to `docs/zensical.toml` and check narrow and wide layouts.
