# CostcoPrices

A personal price tracker for warehouse-club shopping. Upload a photo, screenshot or PDF of
a receipt, and Claude vision reads every line item. Review the result, confirm it, and the
app shows which items are new and which prices changed since your last purchase. Over
time you get a price history for everything you buy, along with shopping lists that
estimate their cost from the latest prices.

**Stack:** React 19 + TypeScript (Vite, Tailwind CSS, TanStack Query) · Python / FastAPI ·
async SQLAlchemy 2 + Alembic · Neon Postgres (SQLite for offline dev) · Claude API (vision)

---

## What it does

- **Receipt import.** Upload one or more receipt images or a PDF (rendered to images
  first). Claude extracts the header and every line: item code, description, price
  and tax type.
- **Receipt quirks handled in the prompt.** These include quantity lines (`4 @ 14.99`),
  coupon lines that discount another item (`376153 /1456653 3.20-`), items priced by
  weight, and repeated page headers and footers that must be ignored.
- **Review before saving.** Parsed lines appear in a review dialog, so you can fix
  anything before it's committed. A receipt barcode stops the same receipt from being
  imported twice.
- **Import report.** After each receipt, shows which items are new, which already
  existed, and how each price compares with what you paid before.
- **Price history.** Every purchase is recorded with its shopping date, including price
  per pound for weighed items. Prices are ordered by *when you shopped*, not when you
  imported, so importing an old receipt doesn't overwrite a newer price.
- **Friendly names.** Give terse receipt codes like `PRONAMEL TP` a readable name, and
  edit prices or add items by hand.
- **Shopping lists.** Build lists from your items and see an estimated total from
  current prices.

---

## How it's built

- **Backend.**
  - FastAPI with routers kept thin: the logic lives in service classes, injected per
    request with that request's database session.
  - Services raise domain errors (`NotFoundError`, `ConflictError`) that the app maps to
    HTTP status codes in one place.
  - "Current price" and "price before this receipt" each have a single definition, in
    `services/pricing.py`.
- **Data.**
  - Async SQLAlchemy 2 on Neon Postgres (SQLite for offline development), with Alembic migrations and items, price history,
    receipts and shopping lists as separate tables.
  - All Pydantic request and response models live in one module, and all TypeScript
    types in one file (`frontend/src/types`).
- **Frontend.** A React + TypeScript SPA with TanStack Query for server state and
  Tailwind for styling.
- **Launcher.**
  - `main.py` rebuilds the frontend only when the build is out of date and serves it from
    FastAPI.
  - With `--dev`, it runs Vite and uvicorn with hot reload instead.
  - Ports are assigned by the OS on each launch, and the app registers itself with a
    local Caddy proxy at a stable `http://costco.localhost`.

### Built with AI coding agents
The app started from a one-page description of what I wanted ([prompt.txt](prompt.txt))
and was built with Claude Code under the shared Dev-Standards rules (loaded through
[CLAUDE.md](CLAUDE.md) and [AGENTS.md](AGENTS.md)). An AI code review is in
[docs/](docs/).

---

## Getting started

### Prerequisites
- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Node.js and npm
- An Anthropic API key
- The sibling `infra` repo checked out at `../infra`. It provides the `zt-common` package
  (installed by `uv sync`) and the shared dev Caddy.

### Setup

```bash
cd backend
uv sync
cp .env.example .env    # set ANTHROPIC_API_KEY; the defaults are fine for the rest
uv run alembic upgrade head
```

### Run

```bash
python main.py          # build the frontend if needed, then serve at http://costco.localhost
python main.py --dev    # Vite + uvicorn with hot reload, at the same URL
```

The direct ports are printed at startup. Interactive API docs are at `/docs` on the
backend port.

### Remote use (phone over Tailscale)

`python main.py` is for the dev machine only. The live instance runs as a Docker container
on an always-on Ubuntu server, reached over Tailscale and protected by a shared access token
(`APP_ACCESS_TOKEN`; leave it empty locally to skip the login).

- [docs/SERVER_RUNBOOK.md](docs/SERVER_RUNBOOK.md): server setup, data migration, backups and troubleshooting.
- `.\deploy.ps1 -Server user@host`: checks that the tree is clean, pushed and the lockfile is fresh, then
  pulls, rebuilds on the server and verifies the new version through `/api/health`.
- The version lives in one place, `backend/pyproject.toml`; bump it before every deploy. The
  app footer shows the running version.

### Tests

```bash
cd backend
uv run pytest
cd ../frontend
npm run lint
```

---

## License

Source-available under the [PolyForm Strict License 1.0.0](LICENSE). Copyright © 2026
ZombieTech LLC. A personal project, not affiliated with or endorsed by Costco Wholesale.
