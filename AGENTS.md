# Coding Agent Instructions

Guidance on how to navigate and modify this codebase.

## What This App Does

chore-points is a household chore tracker. Admins assign one-off and recurring chores
to one or more members. Members submit their own claims, admins decide each claim, and
members cash points in for money at a configurable rate. A chore settles when at least
one claim is approved and no claims remain pending. Each approved member earns an equal
share, rounded up. The app runs as one Cloudflare
Python Worker (FastAPI) that serves a React frontend from Workers Static Assets, with
state in D1 and sign-in through Google.

## Keep Household Details Out Of The Repo

The repository is public. Never commit names, email addresses, amounts or anything
else that identifies the household. Real values live in the D1 database, the
Cloudflare dashboard and the owner's 1Password; the repo carries only placeholders.

## Code Change Requirements

- Whenever code is changed, ensure all prek hooks pass (`prek run --all-files`) and
  all tests pass (`uv run pytest -n logical --color=no` and
  `pnpm --dir frontend test`). Newly added code must keep full branch coverage.
- Use the uv CLI for Python dependency changes and pnpm for frontend ones. Do not edit
  `pyproject.toml`, `uv.lock`, `package.json` or `pnpm-lock.yaml` by hand.
- Diagnose bugs before patching; prefer minimal repros and root-cause fixes.
- Update documentation whenever behaviour or features change.

## Project Structure

- `src/worker.py` – Worker entry point; adapts the FastAPI app to the Workers runtime.
- `src/chore_points/` – Backend code. Must stay importable under plain CPython so the
  tests can run without the Workers runtime.
- `migrations/` – D1 schema changes, applied in filename order by
  `wrangler d1 migrations`. Never edit one that has been merged; add another.
- `scripts/` – Operator tools: seed users from 1Password, and stand in for Google
  sign-in locally.
- `tests/` – Pytest suite mirroring `src/chore_points/`.
- `frontend/` – Vite + React + TypeScript app, built to `frontend/dist/`.
- `wrangler.toml` – Worker, assets and binding configuration.
- `pyproject.toml` / `uv.lock` – Python dependencies; the runtime set is what
  pywrangler bundles into the Worker.
- `package.json` / `pnpm-workspace.yaml` / `pnpm-lock.yaml` – pnpm workspace pinning
  wrangler at the root and holding `frontend/`.
- `mise.toml` – Node, pnpm, uv and prek versions, with a 7-day minimum release age.
- `.github/workflows/deploy.yml` – Migrates D1 and deploys the Worker on each push to
  `main`. Migrations run first, so each must work with the Worker already deployed.
- `.github/workflows/update.yml` – Weekly PR bumping every pin to the newest release
  past the cooldown; Dependabot does the same for Action SHAs. Never bump pins by hand.
- `prek.toml`, `ruff.toml`, `ty.toml`, `biome.json`, `frontend/.oxlintrc.json`,
  `.rumdl.toml`, `.ryl.toml`, `typos.toml`, `.complexipy.toml` – Linter configuration.

## Python Workers

- The Python version follows `compatibility_date` in `wrangler.toml` (3.14 from
  2026-09-01). Keep `requires-python` and `ty.toml` in step with it.
- Runtime dependencies must be pure Python or ship Pyodide (PyEmscripten) wheels.
- `uv.lock` resolves for CPython, but the Worker runs whatever version Pyodide's index
  ships, so `uv audit` says nothing about a compiled package there. Check the version
  `pywrangler sync` writes to `pylock.toml` before adopting one.
- Import the `workers` module only from `src/worker.py`; it does not exist under
  CPython.
- Parse JSON with Pydantic models, or `pydantic_core.from_json` where no model fits.
  Never use the stdlib `json` module.

## Security Invariants

- All browser API routes use the browser router's dependencies in `create_app`.
  Require a verified Google ID token for a known user and same-origin JSON for writes.
- Browser admin routes also require the user's current admin role. Approving, listing
  and disconnecting agents use the same guards, scoped to the signed-in admin.
- MCP lives at `/api/mcp` on its own router. Validate any supplied Origin and require
  an access token from a live session owned by a current admin for each JSON-RPC
  request. Each credential is accepted only on its own API.
- Only these routes take no credential. Never add another without a reason as strong:
  - `/.well-known/oauth-protected-resource/api/mcp` and
    `/.well-known/oauth-authorization-server` publish fixed, public metadata.
  - `POST /api/oauth/register` stores nothing. The client ID is the registration
    itself, unsigned, so approval checks its redirect URIs again.
  - `POST /api/oauth/token` acts only on a live code with its PKCE verifier, or a
    session's refresh token.
- Send codes only to `oauth_client.py`'s redirect allowlist, matched whole. Refuse
  anything else on the page, never by redirecting.
- Store only digests of codes and tokens, and keep both out of logs and errors.
- Take identity and role from the route's authentication dependency, never from
  request data.
- Member routes read and change only claims belonging to `CurrentUser`. Members can see
  co-assignee display names on their own chores.
- Deleted chores remain in D1 to preserve ledger references and the cron's schedule.
  Exclude them from lists and refuse further actions on them.
- Points change only by appending ledger entries. Settlement credits each approved
  member atomically with the final decision. Read totals from the `balances` view.
- Never add an authentication bypass for development; use `scripts/dev_identity.py`.

## Code Style

- Follow the Google Python Style Guide with Google-style docstrings.
- Use precise type hints. Avoid `Any`, type casts and type ignores unless a
  third-party dependency leaves no alternative.
- Keep comments to an absolute minimum; prefer clear names.
- Keep imports at module top unless avoiding circular imports.
- Stage new files before running prek so they are included in checks. If prek applies
  fixes, rerun it to confirm a clean pass.

## Development Environment / Terminal

- Install the toolchain with `mise install`, then `uv sync` and `pnpm install`.
- Run the Worker locally with `uv run pywrangler dev` (serves on
  `http://localhost:8787`) and the frontend dev server with `pnpm --dir frontend dev`,
  which proxies `/api` to the Worker. The README has the full start order.
- Use `uv run python` for ad-hoc Python.

## Automated Tests

- Use pytest for the backend and Vitest with Testing Library for the frontend.
- Tests treat warnings as errors.
- Only use test functions (no classes). Put setup into fixtures or parameters.
- Use explicit `pytest.param` entries with meaningful `id` strings for parametrized
  tests.
- Skip test docstrings and comments; describe intent through test names.
