# Sprite deployment checklist

This checklist is for the later, separately approved deployment step. Local implementation did not perform any Fly.io or Box operation.

## 1. Prepare Box seed files

Upload only these fictional files to Box root or one first-level folder such as `Year-End Defense Sweater FAKE`:

```text
seed/01-unsettled-receipts-FAKE.csv
seed/02-buyma-inbound-FAKE.csv
seed/03-invoice-note-FAKE.txt
seed/04-new-year-cards-FAKE.txt
seed/05-sweepstakes-deadlines-FAKE.txt
seed/06-home-reset-FAKE.csv
```

Do not upload real receipts, invoices, customer data, account data, or private notes.

## 2. Create and constrain the Sprite

After human approval:

1. Create one demo Sprite with a recognizable name prefix, for example `year-end-sweater`.
2. Set the Sprite monthly spending cap immediately and read it back.
3. In the Box connector access policy, grant access only to that Sprite name prefix or label.
4. Do not enable access for all Sprites.
5. Confirm the Fly.io account, organization, plan, credit, and card status before any action that could bill.

## 3. Copy the app to the Sprite

Copy this directory to the Sprite, for example:

```text
/home/sprite
```

No package installation is required. The app uses Python standard library only.

## 4. Verify connector discovery inside the Sprite

```bash
sprite-env connectors find box
```

Expected: `match` is `connected`, and `connector.gateway_base_url` is present. Do not paste the gateway URL, connection ID, account email, or any credential into public material.

If the result is `restricted`, update the connector access policy for the demo Sprite and run discovery again. If it is `available` or `none`, stop and fix connector setup; the app will otherwise show **SEED FALLBACK**.

## 5. Register the HTTP service

From a machine with flyctl logged in:

```bash
fly sprites services register year-end-sweater http --port 8080 --cwd /home/sprite --env DEMO_TODAY=2026-12-28 -- python3 app.py
```

The app listens on `0.0.0.0:8080` by default.

Optional deterministic demo date:

```bash
fly sprites services register year-end-sweater http --port 8080 --cwd /home/sprite --env DEMO_TODAY=2026-12-28 -- python3 app.py
```

Use the service registration form supported by the actual Sprite image; verify with the Sprite's own help or `/.fly/AGENTS.md` if command syntax differs.

## 6. Verify before public access

Open the private Sprite URL and confirm:

- Header says **FAKE DATA ONLY**.
- Source badge says **BOX CONNECTED**.
- Files read lists the six FAKE seed files.
- Proposal shows score, reasons, evidence, source filename, approve, and reject.
- Reject leaves open count and fingerprint unchanged.
- Approve decreases open count by exactly one.
- Box contains `year-end-defense-status-FAKE.json` after approval.
- Refresh keeps the approved item done.
- `/healthz` returns `ok: true` and `source_mode: "box"`.

If the badge says **SEED FALLBACK**, do not record the Box-prize demo yet. Fix connector access or seed placement first.

## 7. Public demo and submission

Only after human approval:

1. Make the `http` service URL public.
2. Re-open the public URL in a private/incognito context.
3. Record the 60-second demo using `docs/DEMO_SCRIPT_60S.md`.
4. Push the approved code to `nifoche/flyio-hackmas-2026-agent` without overwriting existing README/TIMELINE history.
5. Publish the social post tagging `@flydotio`.
6. Submit the Hack-mas form with repository URL, demo URL, Box connector, description, and social post URL.
7. Append real dates and URLs to `TIMELINE.md` using `docs/TIMELINE_APPEND.md` as the template.

## Rollback / stop conditions

- Stop if the account or organization does not match the approved one.
- Stop if a card is required or a paid plan is proposed.
- Stop if connector discovery returns `restricted`, `available`, or `none`.
- Stop if the page shows real data or anything not marked FAKE.
- Stop if reject changes the fingerprint or approve changes more than one item.
- To revoke access, remove the demo Sprite from the Box connector policy or disconnect the Box connector in Fly.io.
