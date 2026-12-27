# SharePoint setup

Clearance writes CSV files on your Mac. You import them into SharePoint by hand.

**App registration: none needed.** No Entra ID app, Graph permissions, tenant ID, site ID or
secret. This follows decision 1 in `CLAUDE.md` (no Microsoft Graph).

These steps have not been tried against a real tenant.

## Make the files

```
uv run python -m clearance.sync REGISTRY OUTPUT --dry-run
uv run python -m clearance.sync REGISTRY OUTPUT
```

- `REGISTRY` holds `counterparties.yaml`, `ndas/` and `events/`.
- `OUTPUT` gets five CSV files and `index.db`. Keep it outside this repo: it holds NDA content.
- `--dry-run` prints what changed since the last export in `OUTPUT` and writes nothing.
- `--as-of 2026-12-31` computes status for another day. The default is today.
- A real export is refused until the rules engine (`clearance.rules.evaluate`) exists.

## Permissions

- You: edit, to import.
- Attorneys: read on every list, and edit on Review Queue only.
- Executives: read on NDAs, Counterparties, Aliases and Events.

## First import

1. In SharePoint choose New > List > From CSV, once per file.
2. Set each column type from the tables below. Do not accept a guessed type.
3. Check that the row count matches the count the command printed.

Use **multiple lines** where it says so: a single line of text holds only 255 characters.

SharePoint blocks views that read more than 5,000 items. For NDAs and Review Queue, index the
columns marked "index" early, and filter every view on one of them.

## Later imports

"From CSV" makes a new list; we found no documented way to use it to update one.

1. Run `--dry-run` and save what it prints. The real run replaces the files it compares against.
2. Run the real export.
3. In the list, choose Edit in grid view. Change the `~` rows, add the `+` rows, delete the `-` rows.
4. If only `status_as_of` changed, the status is the same but the date shown is now old. Update
   that column for all rows, so nobody reads an old date as today's answer.

In Review Queue, never overwrite `assigned_to`, `status` or `resolution`. People fill those in
SharePoint, and the export always has them as blank, Open and blank. A task marked `-` no longer
needs review.

## List columns

"Text" means single line of text. "Choice" columns take exactly the values listed.

### NDAs (`ndas.csv`)

| Column | Type | Notes |
| --- | --- | --- |
| nda_id | Text | Key, unique, index |
| counterparty_id | Text | Index |
| counterparty | Text | Name as written in the NDA, index |
| our_entity | Text | |
| nda_type | Choice | Evergreen, Fixed, AutoRenew, Engagement |
| direction | Choice | Mutual, One-way (we disclose), One-way (they disclose) |
| effective_date | Date only | |
| term_months, outer_limit_months, renewal_term_months | Number | |
| nonrenewal_notice_days, termination_notice_days | Number | |
| day_basis | Choice | calendar, business |
| survival_basis | Choice | From end, From disclosure, Perpetual, None. "None" means no clause; blank means not extracted |
| survival_months | Number | |
| trade_secret_carveout | Choice | Yes, No |
| affiliate_coverage | Choice | Yes, No, Unclear |
| affiliate_confirmed_by | Text | |
| purpose_scope | Multiple lines | Plain text |
| governing_law | Text | |
| signed_status | Choice | Fully, Partially, Unsigned |
| review_status | Choice | Unreviewed, Verified, Needs Review |
| owner | Text | |
| supersedes_nda_id | Text | |
| source_url | Multiple lines | Link to the master PDF |
| sha256 | Text | |
| min_confidence | Number | 2 decimals |
| status_as_of | Date only | The day the status is for. Show it next to every status |
| sharing_status | Choice | Active, Expired, Terminated, Not Yet Effective, Unknown, Needs Review. Index |
| protection_status | Choice | Protected, Lapsed, Depends on disclosure date, Needs Review |
| rule_fired | Text | |
| status_reason, protection_reason, warning | Multiple lines | Plain text |
| dates_used | Multiple lines | Plain text |
| computed_end_date, survival_end_date | Date only | |
| protected_if_disclosed_on_or_after | Date only | |

### Counterparties (`counterparties.csv`)

| Column | Type | Notes |
| --- | --- | --- |
| counterparty_id | Text | Key, unique |
| legal_name, normalized_name | Text | |
| parent_id | Text | Blank if no parent is known |
| relationship_status | Choice | Confirmed, Unknown relationship. Blank if no parent |
| corp_status | Choice | Active, Renamed, Acquired, Dissolved |

### Aliases (`aliases.csv`)

| Column | Type | Notes |
| --- | --- | --- |
| alias_id | Text | Key, unique |
| counterparty_id | Text | |
| alias, normalized_alias | Text | |
| alias_type | Choice | Former name, DBA, Spelling, Acquired entity |
| valid_from, valid_to | Date only | |
| source | Text | |

### Events (`events.csv`)

| Column | Type | Notes |
| --- | --- | --- |
| event_id | Text | Key, unique |
| nda_id | Text | |
| event_type | Choice | Amendment, Renewal, Termination, Non-renewal |
| effective_date, notice_sent_date, notice_received_date | Date only | |
| changed_field, new_value | Text | |
| on_file | Choice | Yes, No |
| signed_status | Choice | Fully, Partially, Unsigned |
| reference | Text | |
| source_url | Multiple lines | |
| sha256 | Text | |

### Review Queue (`review_queue.csv`)

| Column | Type | Notes |
| --- | --- | --- |
| id | Text | Key, unique |
| nda_id | Text | Index |
| field_name | Text | |
| reason | Multiple lines | Value, confidence, page and quote |
| assigned_to | Text | Filled in SharePoint |
| status | Choice | Open, Resolved. Index |
| resolution | Multiple lines | Filled in SharePoint |
