# Year-End Defense Sweater

**A personal agent on a Fly Sprite that knits fictional year-end loose ends from Box into one gloriously ugly defense line — then asks before changing exactly one stitch.**

Built for **Fly.io Hack-mas**. The sweater is intentionally hideous. The safety model is not.

**Live demo:** <https://year-end-sweater-caplf.sprites.app>  
**Repository:** <https://github.com/nifoche/flyio-hackmas-2026-agent>

![Status](https://img.shields.io/badge/data-FAKE%20ONLY-ff6b9d)
![Runtime](https://img.shields.io/badge/Python-standard%20library%20only-2563eb)
![Connector](https://img.shields.io/badge/Box-Sprites%20connector-006b3f)

## What it does

At year-end, the loose ends are scattered: an unsubmitted receipt in one CSV, an inbound parcel in another, an invoice note, New Year cards, and a sweepstakes deadline hiding in a text file.

Year-End Defense Sweater:

1. Discovers the Box connector from inside the Sprite.
2. Reads fictional CSV and text files from Box root and first-level folders.
3. Scores every open item by deadline, amount, waiting time, and category.
4. Explains why one item should be defended next.
5. Waits for a human decision.
6. **Reject:** changes nothing and writes nothing. The before/after fingerprint stays identical.
7. **Approve:** processes exactly one item and records it in a small `year-end-defense-status-FAKE.json` file in Box.
8. If Box is unavailable, restricted, empty, or unreadable, falls back to bundled fictional seed data and labels the page **SEED FALLBACK**.

All demo records are fictional and marked **FAKE DATA**. No real receipts, invoices, parcels, cards, campaigns, people, companies, or accounts are referenced.

## Agent loop (plan / compare / counterfactual / verify)

The demo page shows the agent's reasoning, recomputed deterministically from the Box files on every scan:

- **Plan** — how many files were read and how many open items were scored.
- **Compare** — the runner-up, the point margin, and the per-component edges (deadline / amount / waiting / category).
- **What would change my mind** — the smallest deadline, waiting-time, or amount change (single or combined) that would flip the ranking, found by re-scoring counterfactual copies of the runner-up.
- **Verify** — reject is a no-op with an identical fingerprint; approve writes the Box status file first and processes exactly one item; a failed write leaves the item open.

No LLM is used: the same input always produces the same proposal, which keeps the demo reproducible and the safety properties auditable. The demo date is fixed at **2026-12-28** (badge on the page, `DEMO_TODAY`); all relative deadlines are counted from that date.

Score components (max 100): deadline up to 40, amount up to 25 (log-scaled), waiting time up to 20, category up to 15. The top proposal scores 85: deadline 28 + amount 24 + waiting 18 + category 15.

## Why Box?

Box is the agent's filing cabinet, not a decorative logo:

- The agent discovers the connected Box account through the Sprites connector gateway.
- It lists the root folder and first-level folders.
- It downloads small CSV/text task files through the gateway.
- It reads a previous status JSON so processed items stay processed after restart.
- After human approval, it uploads or versions the status JSON through the Box connector.
- The Sprite never receives or stores a Box OAuth token. The gateway attaches the credential.

Gateway paths used:

```text
GET  {gateway_base_url}/2.0/folders/{folder_id}/items
GET  {gateway_base_url}/2.0/files/{file_id}/content
POST {gateway_base_url}/upload/files/content
POST {gateway_base_url}/upload/files/{file_id}/content
```

The upload multipart body sends `attributes` before `file`, as required by the Box connector upload path.

## Why a Sprite?

The agent is meant to live beside the connector:

- Sprites 2 discovery uses `sprite-env connectors find box`.
- The HTTP discovery fallback uses `http://sprite.internal/v1/gateway/list?provider=box`.
- Sprites 1 fallback uses `https://api.sprites.dev/v1/gateway/list?provider=box`.
- No provider token is copied into the Sprite, repository, environment, or browser.

## Run locally

Requirements: Python 3.11+ recommended. No packages to install.

```bash
cd flyio-year-end-sweater
FORCE_SEED_FALLBACK=1 DEMO_TODAY=2026-12-28 PORT=8080 python3 app.py
```

Open <http://127.0.0.1:8080>.

Useful endpoints:

- `/` — sweater UI
- `/healthz` — health and source mode
- `/api/state` — JSON state, ranking, proposal, log, and before/after proof

Run tests:

```bash
python3 -m unittest discover -s tests -v
```

## Seed files for Box

Upload these fictional files to Box root, or to one first-level folder such as `Year-End Defense Sweater FAKE`:

```text
seed/01-unsettled-receipts-FAKE.csv
seed/02-buyma-inbound-FAKE.csv
seed/03-invoice-note-FAKE.txt
seed/04-new-year-cards-FAKE.txt
seed/05-sweepstakes-deadlines-FAKE.txt
seed/06-home-reset-FAKE.csv
```

The app creates `year-end-defense-status-FAKE.json` only after the first approval in Box mode.

## Run on a Sprite

The exact Sprite creation, connector access grant, spending cap, public URL, and submission steps require human approval and are listed in `docs/SPRITE_DEPLOYMENT.md`.

Short version inside a Sprites 2 Sprite:

```bash
sprite-env connectors find box
fly sprites services register year-end-sweater http --port 8080 --cwd /home/sprite --env DEMO_TODAY=2026-12-28 -- python3 app.py
```

Before making the URL public, grant the Box connector only to the demo Sprite (name prefix or label), set the Sprite spending cap, upload only the FAKE seed files, and verify the page says **BOX CONNECTED**.

## Configuration

| Environment variable | Purpose |
|---|---|
| `PORT` | HTTP port. Default `8080`. |
| `HOST` | Bind host. Default `0.0.0.0`. |
| `DEMO_TODAY` | Optional `YYYY-MM-DD` date for deterministic demos/tests. |
| `FORCE_SEED_FALLBACK=1` | Do not contact Box; use bundled seed data. |
| `BOX_GATEWAY_BASE_URL` | Explicit connector gateway base URL override. |
| `SPRITES_GATEWAY_BASE_URL` | Gateway root, combined with `BOX_CONNECTION_ID`. |
| `BOX_CONNECTION_ID` | Box connection ID used with `SPRITES_GATEWAY_BASE_URL`. |
| `SPRITES_GATEWAY_LIST_URL` | Explicit connector list endpoint override. |
| `ENABLE_SPRITES_GATEWAY_LIST=1` | Allow built-in Sprites 2/1 gateway list discovery outside an obvious Sprite environment. |
| `SPRITE_ENV_COMMAND` | Explicit `sprite-env` executable path. |
| `BOX_API_PREFIX` | Box API prefix after gateway base. Default `/2.0`. |
| `BOX_UPLOAD_PATH` | New-file upload path. Default `/upload/files/content`. |
| `BOX_UPLOAD_VERSION_PATH` | Version upload path template with `{file_id}`. |
| `DEMO_ACTION_TOKEN` | Optional extra token required for approve/reject/refresh POSTs. |
| `DEBUG_HTTP=1` | Enable HTTP request logging. |

## Safety properties

- Fictional data only.
- Read-only scan and refresh.
- Reject is a task-state no-op.
- Approve processes one proposal only.
- In Box mode, the status write happens before the in-memory task is marked done.
- If the Box write fails, the task remains open.
- No Authorization header is sent by the app; the Sprites gateway owns the credential.
- Form POSTs require a per-process CSRF token.
- Optional `DEMO_ACTION_TOKEN` can protect actions on a public demo URL.
- Public JSON omits Box file IDs; source filenames remain visible as evidence.
- Box files larger than 256 KiB are ignored for this MVP.

## Project layout

```text
app.py                         # agent, Box client, UI, HTTP server
seed/                          # fictional Box seed files
tests/test_app.py              # unit tests
docs/DEMO_SCRIPT_60S.md        # 60-second demo script
docs/SUBMISSION_COPY.md        # Box / Ugliest Sweater / grand-prize copy
docs/SPRITE_DEPLOYMENT.md      # Sprite deployment checklist
docs/TIMELINE_APPEND.md        # timeline entry template
tools/                         # Box seed upload, demo verification, and reset helpers
```

## Known limits

- This MVP parses structured CSV/text records; it does not OCR receipts or infer tasks from arbitrary prose.
- It scans Box root and up to ten first-level folders, not an unlimited recursive tree.
- It records approval in a status JSON; it does not submit expenses, send invoices, mail cards, or enter sweepstakes.
- Public-demo action protection is intentionally simple because all data is fictional.

## Provenance and AI use

- The project was created during the Fly.io Hack-mas period, beginning on 2026-12-28 (Mon) JST.
- Theme research used OpenCode (`glm-5.3`) for ten scored iterations.
- AI assistance was used to implement and test the Python standard-library app, fictional seed data, documentation, and deployment helpers in this repository.
- No third-party code or templates are included. Runtime dependencies are limited to the Python standard library.
- See `TIMELINE.md` for the append-only project history.
