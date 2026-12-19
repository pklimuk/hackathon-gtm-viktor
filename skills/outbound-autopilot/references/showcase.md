# Alex's Direct and Partner walkthrough

Use the supplied [ICPs](../data/showcase/icp.md), [filters](../data/showcase/icp_filters_check_list.md), [voice](../data/showcase/personal_comms.md), [brand](../data/showcase/brand_comms.md), [LinkedIn](../data/showcase/outbound_message_linkedin_template.md), [email](../data/showcase/outbound_message_email_template.md) and [objections](../data/showcase/objections.md). Everything in this walkthrough is fictional. Never call providers, follow booking links, create real jobs, read an inbox or import live records.

Run commands from the repo root using this prefix, substituting the actual skill path if installed elsewhere. Retain the same database path across turns.

```sh
python3 skills/outbound-autopilot/scripts/outbound.py --db .outbound-state/alex.sqlite3 showcase start
```

Replace the final word with the action below. The CLI handles each turn in a transaction. The first run starts Alex in Direct. Later invocations continue the selected bucket. Only an explicit reset starts a fresh run and clears current ownership and decisions. Previous runs remain in SQLite.

## Present a single decision

- Use `start`, `switch --bucket Partner`, `switch --bucket Direct`, or `next`. Show the returned card only. Do not select another prospect on the employee's behalf.
- Heading **Demo · channel · position/total · automation confidence N/100**. Then name, role and company. Include the specific signal, supporting mock evidence and what remains unknown. Prospect fit and automation confidence are independent. If practice is true label it extra synthetic practice.
- For Partner show the synthetic sample A/B/C, cutoff, flags and human-reviewed carrier drafts for flagged orders only. Promised dates and status for actual orders remain unverified. Show the email subject and body exactly. Preview a different cutoff with `shipments --days 4`. For an explicit revision use `edit ID --token TOKEN --days 4 --reason "…"` to update the draft and subsequent samples.
- If prior_feedback applies, compare the proposed draft with original_template. Explain one concrete change. If an explicit writing preference needs more than the template handles, apply it using `guide ID --token TOKEN --text "…" --reason "…"` before showing the card. Use only this lead's facts. This assistant-authored adjustment earns no points. Never change a human revision. If a preference does not apply say so. No invented outcomes, savings or guarantees.
- Quote the exact stored draft. End with **Approve · Edit · Reject**. Wait. Never approve silently. Keep the token of the shown version. If stale, display the current card and ask again.

## Decisions and controls

- `approve ID --token TOKEN` adds 10 and simulates a short thread. Use the returned dialogue and show the mock Tuesday 10am Warsaw slot only if booked. The optional rehearsal flag `--reply no`, `--reply complex`, `--reply spreadsheet` or `--reply interested` selects a fictional reaction when explicitly requested. Declines stop. Complex cases go to a human.
- `edit ID --token TOKEN --text "…" --reason "…"` adds 3 and stays pending. Ask for the revision or reason if missing. Show the new version and wait again.
- `reject ID --token TOKEN --reason "…"` subtracts 10 and removes the prospect. Ask for a missing reason. After rejection or approval wait for “next”.
- `ledger`, `status`, `vrm`, `thread ID`, `pause`, `resume`, `takeover ID`, `opt-out ID`, `reset`. Pause and opt-out take priority. Resume only on request. The mock job definitions have paused schedules. A turn manually runs a cycle. Never schedule anything. `day` explicitly advances one simulated day.
- Confidence is clamped per employee and bucket. At 80+, only newly discovered eligible prospects advance automatically. Existing cards require approval. Cap first touches at 10 per employee per simulated day and pending reviews at 25 across both buckets. No retries on a stale decision.
- When explicitly asked for extra practice, use `practice` for one additional fictional lead at a time in the active bucket. Use `practice --count N` only for an explicitly requested batch. Never fill a queue by inventing prospects. Report automatic threads from the result. If no cards remain, say so.
