# chore-points

A small household chore tracker. Admins assign one-off and recurring chores, members
submit them when done, and approved chores earn points that cash in for pocket money
at a configurable rate.

## Stack

- Backend: FastAPI on Cloudflare Python Workers
- Database: Cloudflare D1 (SQLite)
- Frontend: React and TypeScript, built with Vite and served as Workers Static Assets
- Sign-in: Google ID tokens, verified by the Worker

## Development

```sh
mise install
uv sync
pnpm install
uv run pytest -n logical
pnpm --dir frontend test
pnpm build
```

To run the app, create an admin and a member in the local database and start each server
in its own terminal, in this order:

```sh
pnpm exec wrangler d1 migrations apply chore-points --local
pnpm exec wrangler d1 execute chore-points --local --command \
  "INSERT INTO users (email, display_name, role) VALUES
  ('a@example.com', 'A', 'admin'), ('m@example.com', 'M', 'member')"
uv run python scripts/dev_identity.py a@example.com
uv run pywrangler dev
pnpm --dir frontend dev
```

`dev_identity.py` stands in for Google sign-in: it signs a token for that email and
serves the certs that verify it, so the Worker checks identity locally exactly as it
does in production.

## Shared chores

Assign a chore to one or more members. Each member hands in their own work, and an
admin approves or rejects each claim. The chore settles once at least one claim is
approved and every submitted claim has a decision. Until then, approved claims show
that points are pending, and members can hand in rejected claims again.

At settlement, the approved members split the points equally, rounded up for each
member. A sole approved member earns all the points. The admin can see who has not
handed in before approving a lone claim. Once settled, the chore closes to further
claims. Use Edit to change the title, points or due date before settlement or expiry.
Change assignees before anyone hands in. Delete hides the chore and closes any
undecided claims. Points already credited stay in the member's balance.

For recurring chores, choose whether an edit or deletion also applies to future
instances. Editing future instances changes the title, points and fixed assignees of
those not yet created; any later one already created keeps its own. A due-date edit
applies only to the displayed instance. Deleting with future scope stops the series
and removes any later instances already created.
Earlier instances stay.

## Recurring chores

A Cron Trigger runs daily at midnight UTC+8 and creates each recurring chore due on the
date starting then. Running it again creates nothing new. Each run logs one JSON line
with the number created and any template skipped because nobody can take it.

A fixed recurring chore gives every instance to the same set of members. Rotation
starts with one member, then assigns one member per instance. When the next instance
is created, each unclaimed assignment on the previous instance expires. Submitted and
rejected claims remain available for review or resubmission until settlement. The admin
screen keeps expired assignments visible. One-off chores do not expire.

To run the trigger against the local Worker:

```sh
curl http://localhost:8787/cdn-cgi/handler/scheduled
```

## Calendar

**Calendar** shows a month or week of chores, members seeing only their own. Choose a
day to list its chores below the grid, with the same actions as the list. Admins can
choose people to see the chores any of them is on.

Dashed chores marked "scheduled" are turns of recurring chores that the daily run has
yet to create. They follow the current members and series, so changing either can
change them. Deleting or moving one created chore does not bring its turn back.

## Connect an agent

Open **Agent access** in the admin screen and create a named token for each client.
Copy the token when it appears. Tokens expire after 365 days and can be revoked
from the same screen. The server lets the client list members and chores, create
and edit chores, delete them, and approve or reject claims under your current admin access.

- **Claude apps**. Add a custom remote connector using
  `https://<worker-host>/api/mcp`. Choose **API key** as the sign-in method, paste the
  token, and set **Send as** to **Authorization: Bearer**.
- **Claude Code**. In your user MCP configuration, use a reference to a local
  environment variable containing the token.

```json
{
  "mcpServers": {
    "chore-points": {
      "type": "http",
      "url": "https://<worker-host>/api/mcp",
      "headers": { "Authorization": "Bearer ${CHORE_POINTS_TOKEN}" }
    }
  }
}
```

- **Codex**. Set the same environment variable and add the following to your user
  `config.toml`.

```toml
[mcp_servers.chore-points]
url = "https://<worker-host>/api/mcp"
bearer_token_env_var = "CHORE_POINTS_TOKEN"
```

Keep tokens in your client or a secret store. After an interrupted create call,
list chores before retrying to avoid a duplicate.

## Deployed configuration

Each push to `main` applies pending D1 migrations, then deploys the Worker. The workflow
needs two secrets in the `production` GitHub environment: `CLOUDFLARE_ACCOUNT_ID`, and a
`CLOUDFLARE_API_TOKEN` that can edit only Workers Scripts and D1.

Sign-in needs a Google OAuth client of type "Web application", with the app's address
as an authorised JavaScript origin. Its client ID is public, and goes in both
`wrangler.toml` (`GOOGLE_CLIENT_ID`) and `frontend/src/GoogleSignIn.tsx`.

Anyone can open the app's address. The browser API requires a sign-in for a user
listed in the database. A sign-in lasts an hour, the lifetime of Google's token.

Users come from a 1Password secret holding a JSON list of `email`, `displayName` and
`role` (`admin` or `member`). Rerun this after changing it; users dropped from the list
stay in the database:

```sh
uv run python scripts/seed_users.py op://<vault>/<item>/<field> --remote
```

## Licence

Licensed under either of [MIT](LICENSE) or [Apache-2.0](LICENSE-APACHE), at your option.
