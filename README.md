# Viktor outbound autopilot

Open this repo in Codex and say **“Run outbound demo.”** Alex reviews one prospect at a time, teaches the agent how to write and decides when to step in. The demo runs offline with Python 3.10+ and requires no accounts.

## What works today

| Component | Status |
| --- | --- |
| Recorded walkthrough | Runs locally with four fictional prospects, simulated LinkedIn and email conversations, a mock VRM and mock Cal.com bookings. |
| Review and controls | The CLI persists decisions and confidence in SQLite. It checks ownership, duplicate decisions, daily limits, pause, opt-out and takeover. |
| Live prospect research | Verified from a local terminal. Zynt returned five signals. Three BetterContact profile requests via curl yielded one matching profile for human review. |
| Provider access | Zynt health and live profile enrichment worked locally. BetterContact account access and Python profile requests returned HTTP 403 in the sandbox. The cause is unresolved. |
| Production outreach | No live LinkedIn or HeyReach sends, CRM sync, inbox monitoring or calendar bookings. Native Viktor scheduling and marketplace installation remain unverified. |

## What we prepared for the recording

The [demo skill](skills/outbound-autopilot/SKILL.md) uses [four fixed prospects](skills/outbound-autopilot/data/showcase/prospects.csv) so the same decisions can be replayed without provider access. Discovery and enrichment evidence are simulated. The CLI executes the review rules and records the decisions.

| Bucket | Example | Offer |
| --- | --- | --- |
| Direct · LinkedIn | Maya’s apparel team checks prices across 40 SKUs each week. Field Loom is the fictional VRM seed customer. | A weekly report showing competitor price changes. |
| Partner · Email | Eva’s store advertised for a part-time assistant to check late shipments. | A one-store pilot with carrier drafts for human review. |

1. Say **“Run outbound demo”**, then **“Make it shorter because Alex prefers one question.”** The revision stays pending.
2. Say **“Approve”**, **“Next”** and **“Show the ledger”** to see the simulated conversation, the next card and the decision history.
3. Say **“Switch to Partner”** and **“Show me the orders at four days late.”** Synthetic orders A, B and C are 0, 2 and 5 days late. At two days B and C qualify. At four only C qualifies. A preview keeps the draft unchanged.
4. Say **“Reset demo”** for a fresh fictional run. Otherwise the next session continues from SQLite.

### Who handles replies?

The agent handles routine objections and offers Tuesday at 10am Warsaw time on interest. A decline stops the thread. Complex questions go to a person so the agent cannot make unsupported commitments. The employee can pause or take over. Each scripted conversation completes within one CLI turn.

### When does autopilot start?

Confidence starts at zero for each employee and bucket. Approval adds 10, an edit with a reason adds 3, and rejection subtracts 10. The score measures permission to automate, separately from prospect fit. At 80, only newly discovered eligible prospects advance automatically. Queued drafts still need approval. The limits are 25 pending reviews across buckets and 10 first touches per employee per simulated day.

The recording has two prospects per bucket. To rehearse the threshold from a fresh run, approve both Direct cards, then request and approve six extra [practice prospects](skills/outbound-autopilot/data/showcase/practice.csv) one at a time. Request one more. The ninth progresses automatically. The [original Mia and Jordan simulation](skills/outbound-autopilot/references/legacy.md) separately demonstrates commissions and a leaderboard under its own scoring rules.

## Run or package the demo

```sh
python3 skills/outbound-autopilot/scripts/outbound.py --db .outbound-state/alex.sqlite3 showcase start
python3 scripts/package_demo.py
```

See the [walkthrough commands](skills/outbound-autopilot/references/showcase.md). The [two job definitions](skills/outbound-autopilot/data/showcase/jobs.json) are paused and run on demand. The ZIP at `.outbound-state/outbound-autopilot.zip` contains only the offline skill.

## Using real prospects

The separate [live sourcing guide](docs/live-sourcing.md) covers API keys, the ignored `.env` file, profile checks and [the five-company run](docs/live-sourcing.md#observed-run-on-19-december-2026). With `ZYNT_API_KEY` configured, preview live candidates without spending BetterContact credits.

```sh
python3 skills/viktor-sourcing/scripts/source.py --zynt --scan 5 --limit 3
```

The live workflow ends at research review. The observed run matched Engageware’s profile and employer domain. It used no campaign filter, so it established neither Direct nor Partner fit. Real contacts stay outside the demo database and dispatch paths.

For a real deployment, reuse the sourcing adapters, review rules and feedback ledger. Connect verified profiles through a controlled intake step that checks VRM ownership, existing customers, competitors, prior outreach and opt-outs. Add authorized messaging, reply and calendar adapters, then verify delivery receipts, scheduling and takeover before enabling sends.

## What breaks first at 100 employees?

SQLite serializes writers and the demo saves an entire run per transaction. Move to indexed records with unique company and person ownership, scoped employee access, worker leases and a queue. Rate-limit each provider, centralize opt-outs and reconcile delivery receipts before retrying uncertain sends.
