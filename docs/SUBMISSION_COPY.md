# Submission copy

## Agent name

**Year-End Defense Sweater**

## One-line description

A personal agent on a Fly Sprite that reads fictional year-end loose ends from Box, ranks them into an ugly-sweater defense line, and asks before processing exactly one.

## Short description

Year-End Defense Sweater turns scattered year-end files into an approval-first defense line. Running on a Fly Sprite, it discovers the Box connector, reads fictional CSV and text records from Box, scores each open item by deadline, amount, waiting time, and category, then proposes one next move with evidence and reasons. Rejecting the proposal changes nothing and writes nothing; the before/after fingerprint proves it. Approving processes exactly one item and records the decision in a small status JSON in Box through the connector. If Box is unavailable, the agent falls back to bundled fictional seed data and labels itself clearly. All demo data is fake.

## Box partner prize angle

Box is the agent's source of truth. The Sprite discovers the Box connector, lists root and first-level folders, downloads structured task files, reads prior approval status, and writes the updated status JSON after human approval. The OAuth credential stays with the Sprites gateway; the agent never sees or stores a Box token. The demo shows both sides of Box integration: cross-file reading for judgment and a careful, approval-gated write for action.

## Ugliest Sweater angle

The interface is a deliberately over-knitted holiday sweater: clashing red and green bands, dashed score baubles, loud patterns, emoji trim, and task cards arranged as stitches in a defense line. The joke is visual, but the interaction stays legible: one proposal, one approve button, one reject button, and a before/after proof panel.

## Grand-prize angle

Most personal agents either list everything or act too freely. Year-End Defense Sweater does neither. It combines cross-file context from Box, explainable prioritization, a single-action proposal, and a visible safety invariant: rejection is a no-op, approval changes exactly one item, and a failed Box write leaves the task open. It is a small, complete loop for trustworthy personal automation, wrapped in a sweater nobody should wear in public.

## Social post draft

I built **Year-End Defense Sweater** for Fly.io Hack-mas: a Sprite agent that reads fictional year-end loose ends from Box, knits them into an ugly defense line, and asks before changing exactly one stitch. Reject = no change. Approve = one item processed. @flydotio

## Submission fields to fill later

- Public GitHub repository URL: `https://github.com/nifoche/flyio-hackmas-2026-agent`
- Demo URL: `https://year-end-sweater-caplf.sprites.app`
- Social post URL: **to be added after posting approval**
- Connector used: **Box**
