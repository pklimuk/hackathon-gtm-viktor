# Live sourcing with Zynt and BetterContact

Run from the repository root with Python 3.10+, curl and network access to both providers. This is a separate research workflow. The offline demo ZIP contains neither this adapter nor your credentials. Keep local research files under the ignored `.outbound-state/` directory.

## Credentials and connectivity

The offline demo needs no keys. For research, get a key from [Zynt settings](https://app.getzynt.com/settings/api-keys) and [BetterContact API settings](https://app.bettercontact.rocks/api). Choose either setup below.

- **Shell** — Export `ZYNT_API_KEY` and `BETTERCONTACT_API_KEY` in your shell. Open a new interactive terminal after editing `~/.zshrc`. Non-interactive processes may skip this file.
- **Project** — From the repo root, create a private file with `(umask 077 && cp -n .env.example .env)`. Fill in both values in `.env` with a local editor. Use one literal `NAME=value` per line. The CLI reads this file automatically. Nonempty environment variables take precedence. Update both copies if you rotate a key and use both methods.

Git ignores `.env`. Only the blank [.env.example](../.env.example) belongs in the repository. Never paste secrets into chat. Verify connectivity from the repo root without requesting any profiles.

```sh
python3 skills/viktor-sourcing/scripts/source.py --check
```

The check reads Zynt health and BetterContact account status. It prints only statuses, including “not tested” for profiles. It exits successfully when both GET requests succeed. Run the independent profile check separately if account access fails. DNS errors mean the host was unreachable. HTTP 401 means the service rejected the credential.

The account check uses GET `/api/v2/account`. A 403 there does not establish whether profile enrichment works. Run the independent command below with an authorized personal profile URL to test POST `/api/v2/enrich_profile/lead` directly. It makes one potentially billable lookup and prints only status and match flags. It does not require Zynt or a successful account check.

```sh
python3 skills/viktor-sourcing/scripts/source.py --check-profile "$LINKEDIN_PROFILE_URL" --live
```

Set `LINKEDIN_PROFILE_URL` to an authorized personal LinkedIn URL before the profile check. The default profile client is curl. The Python option is `--profile-client python`. Zynt and the account check use Python. The CLI stops on a denial without switching clients or retrying. In our tests, curl succeeded locally while the network-enabled sandbox returned HTTP 403 with the Python client. The cause remains unresolved.

## Preview and run

The first command reads live [Zynt](https://app.getzynt.com/docs) signals without sending profiles to BetterContact. The second runs a fresh search and can spend [BetterContact credits](https://doc.bettercontact.rocks/api-reference/enrich_profile/lead). A preview does not freeze the candidate list.

```sh
python3 skills/viktor-sourcing/scripts/source.py --zynt --scan 5 --limit 3
python3 skills/viktor-sourcing/scripts/source.py --zynt --scan 5 --live --limit 3
```

- `--scan` bounds the number of signals read, sorted by highest score. `received_at` is when Zynt received the signal. Verify publication dates at the original source.
- `--limit` caps profile requests per invocation, including unsuccessful matches. The default is three. Deduplication is per invocation. Reruns can consume more credits.
- `--search "pipeline"` narrows Zynt results. `--bucket Direct` or `--bucket Partner` applies local evidence and role checks. It does not reconfigure Zynt. Without a bucket, review covers identity, employer and broad buyer role only.
- For a fixed input, use an array shaped like [example.json](../skills/viktor-sourcing/example.json) in an ignored file. Preview with `python3 skills/viktor-sourcing/scripts/source.py .outbound-state/zynt.json`. Use real, authorized inputs only with `--live`.
- When no relevant signal appears, the [sourcing skill](../skills/viktor-sourcing/SKILL.md) guides the chat agent through public research for three alternatives. The CLI alone does not browse the web.

## How to read the output

Each line is a JSON object. For a multi-company signal the CLI looks for one company name in the headline. This can miss aliases. It checks contacts on the signal, then searches up to 100 employees if needed. Operations roles rank ahead of general executives within each list. A person attached to a single company without an employer remains unverified until enrichment.

| Status | Meaning and next step |
| --- | --- |
| `preview` | Proposed lookup only. Check the URL and evidence. |
| `needs_company_review`, `needs_domain_or_signal`, `needs_person` | Resolve ambiguity or missing data before enrichment. |
| `excluded`, `duplicate`, `fictional_input` | Skipped. Check exclusions, ownership and input source. |
| `no_match` | The provider returned 404. Verify the input URL. |
| `verify_identity_or_company` | Review the reported mismatch. Do not assume the candidate works at the target. |
| `research` | Resolve the listed evidence or role gaps. Direct requires independent DTC apparel verification. |
| `review` | A profile is available for human review at confidence zero. Check current role, fit, customer status, competitors, prior contact and opt-outs. |
| `over_limit` | No lookup was made for this row. |
| `no_results` | No input rows were found. A provider failure is reported separately. |

The CLI has no live CRM connection or persistent suppression list. Flag known exclusions in local inputs. Never send live results into the mock demo.

## Observed run on 19 December 2026

The second command above ran in a local terminal without a bucket filter. Five signals produced five company rows. Three profile requests produced one matching profile, one employer mismatch and one missing match.

| Company | Outcome |
| --- | --- |
| Wrike | `verify_identity_or_company` — the returned employer domain differed from the target. |
| Barwa | `needs_person` — no eligible contact was selected. |
| osapiens | `no_match` — the lookup returned no profile. |
| Engageware | `review` — the LinkedIn URL and employer domain matched. The reported 201–500 employee range exceeds the example SaaS target of 30–150. |
| J.P. Morgan | `over_limit` — the three-request budget was already used. |

This run verified discovery through profile review. It produced no outreach, bookings or conversion data. Results depend on the workspace, current signals and profile coverage.
