# chore-points

A small household chore tracker. Admins assign one-off and recurring chores, members
submit them when done, and approved chores earn points that cash in for pocket money
at a configurable rate.

## Stack

- Backend: FastAPI on Cloudflare Python Workers
- Database: Cloudflare D1 (SQLite)
- Frontend: React and TypeScript, built with Vite and served as Workers Static Assets
- Sign-in: Cloudflare Access with Google as the identity provider

## Development

```sh
mise install
uv sync
pnpm install
uv run pytest -n logical
pnpm --dir frontend test
pnpm build
uv run pywrangler dev
```

## Licence

Licensed under either of [MIT](LICENSE) or [Apache-2.0](LICENSE-APACHE), at your option.
