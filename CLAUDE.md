# Clearance

An internal NDA registry. It answers: "Do we have a valid NDA with Company X, what does it
cover, and is information we already shared still protected?"

## Hard rules
- **Status is never decided by AI.** Only the rules engine decides status. The LLM only extracts fields.
- **Statuses:** Active, Expired, Terminated, Not Yet Effective, Unknown, Needs Review. Every result returns the rule ID, the dates used, and a plain-English reason.
- **No real NDAs** in this repo or any session. Made-up fixtures only. Never open or request files from the real NDA store.
- **Everything runs locally.** No external APIs. Extraction uses llama.cpp (`llama-server`, OpenAI-compatible endpoint on localhost, JSON schema grammar) on a MacBook Pro, Apple Silicon, 32 GB RAM.
- **Source of truth:** one Markdown file per NDA with YAML front matter, linking to the master PDF in SharePoint by `source_url` and `sha256`.
- **Every extracted value needs a page number and an exact quote.** Unverified values are rejected.
- **Known subsidiaries link to their parent.** A parent's NDA covers a subsidiary only if its affiliate wording says so and an attorney confirmed it; otherwise Needs Review. Unconfirmed relationships show as "Unknown relationship".
- Ask before adding any copyleft dependency (for example AGPL, such as PyMuPDF).

## Keep it simple
- Build the smallest thing that meets the plan. No features, options, abstractions, or config the plan doesn't call for.
- Prefer plain functions and the standard library. No new dependency unless it clearly saves real work; say why when you add one.
- No base classes, plugin systems, or "future-proof" layers. Duplicate a few lines rather than abstract early.
- If you think something extra is worth building, list it under "Ideas" in your final summary instead of building it.

## Scratch files
- You may create scratch files (notes, sample outputs, debug scripts) to work things out. Put them in `scratch/`, which is in `.gitignore`.
- Delete everything in `scratch/` before you finish, and never commit it.
- Real tests under `tests/` are not scratch. Keep them; they are how we prove the rules are right.

## Folder ownership

| Folder | Holds |
| --- | --- |
| `src/clearance/rules/` | Rules engine (Tables A and B), date math, name lookup |
| `src/clearance/ingest/` | File inventory, text and OCR, document classification |
| `src/clearance/extract/` | Field extraction, quote checks, scoring, writing the Markdown files |
| `src/clearance/sync/` | Writing the index and review queue to local files for manual import |
| `src/clearance/models/` | Shared models and file loading |

Each session changes only its own folder and its own tests, such as `tests/test_rules.py`.

Only Session 0 or an approved PR may change `src/clearance/models/`. If you need a schema change, stop and tell the user.

## Commands

- Install: `uv sync`
- Test: `uv run pytest`
- Lint and format: `uv run ruff check` and `uv run ruff format`

## Rules

### Order the rules run in

1. Find the record by name, alias or confirmed parent (A0, A15, A16).
2. Check the data is good enough (A1), and that every referenced amendment is on file and signed (A14).
3. Check the NDA has started (A2).
4. Apply amendments and renewals whose effective date is on or before the chosen date, oldest first.
5. Apply the rules for the NDA’s type (A5 to A13).
6. Check termination (A3, A4). A termination dated after the NDA already ended on its own leaves it Expired.
7. Work out protection status (Table B).

The first rule that decides the answer wins.

### Table A: sharing status

| # | Condition | Status | Reasoning shown |
| --- | --- | --- | --- |
| A0 | No NDA found for the name, its aliases or a confirmed parent | Unknown | “No NDA on file for X or its known names” |
| A1 | A key field (effective date, type, term, signature) is missing or below the confidence threshold and unchecked; the copy isn’t fully signed; or a termination or non-renewal notice has no received date | Needs Review | Names the weak field and its confidence |
| A2 | Chosen date is before the effective date | Not Yet Effective | “Not yet effective until \[date\]” |
| A3 | Termination takes effect (stated date, or notice received plus notice period) before the chosen date | Terminated | Notice date, notice period, termination date |
| A4 | Termination takes effect on or after the chosen date | Active, with warning | “Terminating on \[date\]” |
| A5 | Evergreen, not terminated | Active | “Evergreen since \[date\], no termination on file” |
| A6 | Fixed term, chosen date on or before the end date (after amendments) | Active | Start date plus term gives end date, with each amendment that changed it |
| A7 | Fixed term, chosen date after the end date | Expired | Same calculation |
| A8 | Renews automatically, no notice of non-renewal | Active | Current renewal period and when it ends |
| A9 | Renews automatically, notice of non-renewal received | Active until the final period ends, then Expired | Notice date and when the final period ends |
| A10 | Tied to an engagement, end date known and confirmed (the outer limit applies if earlier) | Active, then Expired after the end date | Engagement, its end date and the source of that date |
| A11 | Tied to an engagement, end date unknown, no outer limit | Needs Review | “Engagement end not recorded” |
| A12 | Tied to an engagement with an outer limit, end unknown, outer date passed | Expired | The outer date |
| A13 | Tied to an engagement with an outer limit, end unknown, outer date not reached | Needs Review | “Ends no later than \[outer date\]” |
| A14 | An amendment or renewal is referenced but not on file, or not signed | Needs Review | “Amendment referenced on page X, not on file” |
| A15 | Search was for a subsidiary with a confirmed parent, and the parent’s NDA has affiliate wording confirmed by a person | Parent’s status, shown as “Covered via parent” | The affiliate clause and who confirmed it |
| A16 | Search was for a subsidiary with a confirmed parent, and the parent’s affiliate wording is not confirmed | Needs Review | “Parent NDA found, affiliate coverage not confirmed” |

A possible parent whose relationship is not confirmed is shown as **Unknown relationship** and is never used as a match.

**Several NDAs for one company.** The answer leads with the most favorable Active NDA, checked ones first, and lists every other NDA under it. If two Active NDAs have different scopes, the answer is Needs Review (rule M1). **Assumption:** when none is Active, Needs Review ranks above Not Yet Effective, which ranks above Expired and Terminated.

### Table B: protection status

| # | Sharing status | Survival terms | Protection | Shown as |
| --- | --- | --- | --- | --- |
| B1 | Active | Any | Protected | “NDA in force” |
| B2 | Expired or Terminated | N months from when the NDA ended | Protected until end date plus N, then Lapsed | The survival end date |
| B3 | Expired or Terminated | N months from each disclosure | Depends on disclosure date | “Information shared on or after \[chosen date minus N\] is still protected” |
| B4 | Expired or Terminated | Perpetual | Protected | The clause, quoted; trade secret carve-out called out |
| B5 | Expired or Terminated | No survival clause found | Needs Review | “No survival term found” |
| B6 | Unknown or Needs Review | Any | Needs Review | Same reason as Table A |
| B7 | Not Yet Effective | Any | Needs Review | “Not yet effective until \[date\]” |
| B8 | Expired or Terminated | Survival fields below the threshold and unchecked | Needs Review | Names the weak field |

**Assumption:** B7 and B8 are rows I added so the code has no gap. Change them if Legal wants different wording.

### Date conventions

- A term’s end date is the start date plus the term, minus one day: 2022-01-15 plus 36 months ends 2025-01-14.
- End dates count as their own day: an NDA ending June 30 is Active on June 30.
- Survival from the end runs to the end date plus N months, inclusive.
- Notice periods run from the date the notice was received. If only the sent date is known, the record is Needs Review (A1).
- Calendar days unless the NDA says business days. **Assumption:** business days skip weekends only, not public holidays.

## Data model

### How the tables relate

```
Counterparty 1-* Alias
Counterparty *-1 Counterparty (parent)
Counterparty 1-* NDA 1-* AgreementEvent (amendment, renewal, termination, non-renewal)
NDA *-* Engagement   (link table: NDA_Engagement)
NDA 1-* Signatory
NDA 1-* ExtractedField   (where each value came from: page, quote, confidence)
NDA 1-* ReviewTask
Document 1-1 NDA or AgreementEvent
Every table -> AuditLog (git history for the Markdown, list history for SharePoint)
```

### Tables

**Counterparty**

| Field | Notes |
| --- | --- |
| id, legal\_name, normalized\_name | normalized: lowercase, no “Inc”, “LLC” or punctuation |
| parent\_id | links to Counterparty, empty if none |
| relationship\_status | Confirmed / Unknown |
| corp\_status | Active / Renamed / Acquired / Dissolved |

**Alias**

| Field | Notes |
| --- | --- |
| counterparty\_id, alias, normalized\_alias |  |
| alias\_type | Former name / DBA / Spelling / Acquired entity |
| valid\_from, valid\_to, source |  |

**NDA**

| Group | Fields |
| --- | --- |
| Identity | id, counterparty\_id, our\_entity, document\_id, supersedes\_nda\_id |
| Type | nda\_type (Evergreen / Fixed / AutoRenew / Engagement), direction (Mutual / One-way: we disclose / One-way: they disclose) |
| Term | effective\_date, term\_months, outer\_limit\_months, renewal\_term\_months, nonrenewal\_notice\_days, termination\_notice\_days, day\_basis (calendar / business) |
| Survival | survival\_basis (From end / From disclosure / Perpetual / None), survival\_months, trade\_secret\_carveout |
| Coverage | affiliate\_coverage (Yes / No / Unclear), affiliate\_confirmed\_by, purpose\_scope, governing\_law |
| Execution | signed\_status (Fully / Partially / Unsigned) |
| Workflow | review\_status (Unreviewed / Verified / Needs Review), owner, min\_confidence |
| Computed by the rules engine, never edited by hand | sharing\_status, protection\_status, rule\_fired, status\_reason, computed\_end\_date, survival\_end\_date, computed\_at |

**AgreementEvent**

| Field | Notes |
| --- | --- |
| nda\_id, event\_type | Amendment / Renewal / Termination / Non-renewal |
| effective\_date, notice\_sent\_date, notice\_received\_date |  |
| changed\_field, new\_value | e.g. term\_months to 36 |
| document\_id, signed\_status, review\_status, on\_file, reference | on\_file is false when the text mentions it but no document exists |

**Engagement** and **NDA\_Engagement**

| Field | Notes |
| --- | --- |
| id, name, counterparty\_id, start\_date, end\_date, end\_date\_confirmed |  |
| end\_date\_source | NDA text / attorney / other system |
| NDA\_Engagement: nda\_id, engagement\_id |  |

**Signatory:** nda\_id, party (Us / Them), name, title, signed\_date

**Document:** id, sharepoint\_url, sha256, file\_name, page\_count, ocr\_used, doc\_type, template\_id, ingested\_at

**ExtractedField:** nda\_id, field\_name, value, confidence (0 to 1), page, source\_quote, method (Rule / LLM / Manual), reviewed\_by, reviewed\_at

**ReviewTask:** id, nda\_id, field\_name, reason, assigned\_to, status (Open / Resolved), resolution

**AuditLog:** entity, entity\_id, field, old\_value, new\_value, changed\_by, changed\_at, source (UI / Pipeline / Rules engine)

**Alert:** nda\_id, alert\_type (Expiring / Survival ending / Needs review), due\_date, recipient, sent\_at

### How the code differs from these tables

The code in `src/clearance/models/` is what counts.

- `NDA` and `AgreementEvent` are also the front matter schemas. They hold `source_url` and
  `sha256` in place of `document_id`.
- `Document`, `AuditLog` and `Alert` are not built. Git history is the audit trail for now.
- Computed fields live only in `StatusResult`, never in a file. A file containing one is rejected.
- `min_confidence` is not stored. Work it out from `confidence` when building the index.
- Directions are written `Mutual`, `One-way (we disclose)` and `One-way (they disclose)`.
- `normalized_name` comes from `normalize_name()`. Use that function everywhere names are matched.

## Files

- `ndas/<nda_id>-<name>.md` holds an NDA. `events/<event_id>-<name>.md` holds an amendment,
  renewal, termination or non-renewal. `events` in the NDA lists the event ids.
- Extracted text goes under `## Page N` headings. See `tests/fixtures/` for examples.
- `counterparties.yaml` holds every company and alias. Load it with `load_counterparties(path)`.
- Load files with `load_nda(path)` and `load_event(path)`. Both return the record and its pages,
  and fail if a value lacks a confidence, or a quote is not on its page.
- "The document does not say" needs no quote: `survival_basis: None`,
  `affiliate_coverage: Unclear`, `signed_status: Unsigned`. An empty field means "not extracted".

## Decisions

Made by the user after the plan was written. They win over the plan.

1. **No Microsoft Graph.** Sync writes the index and review queue to local files, which a person
   imports into SharePoint by hand. Each row shows the date its status was computed for.
2. **Every known company is in `counterparties.yaml`,** including subsidiaries with no NDA. This
   file decides parents and aliases; `parent` and `aliases` in an NDA are only what it says there.
   A subsidiary with no known parent stands alone and is never matched to another company.
3. **Handwriting:** a named attorney can confirm a value the page text can't match, using
   `handwriting_confirmed_by`. It still needs a page and a quote. Extraction never sets this.
4. **Engagement end dates taken from an NDA** need a page and quote in `end_date_evidence`.
5. **The NDA's own termination provisions decide.** NDAs normally spell them out, so extract them.
   Once a termination has taken effect, an engagement NDA is Terminated (A3) even if its engagement
   end date is unknown. If its outer limit passed first, it is Expired (A12). Until the termination
   takes effect, A11 and A13 still apply (Needs Review), and the reason names the termination date.
   If the notice period is needed but missing, the answer is Needs Review (A1), never 0 days.
6. **An NDA is still valid on its termination date.** It is Active that day (A4) and Terminated
   from the next day (A3).
7. **An Active one-way NDA where only they disclose carries a warning** that it does not protect
   what we share. So does one whose direction is not recorded. The status does not change.
8. **Each event has its own `review_status`.** An attorney sets it to Verified to clear a
   low-confidence amendment or notice. Verifying the NDA does not cover its events.

The plan's sample rules code has gaps that can give a wrong status. Do not copy them:

- A missing notice period counts as 0 days.
- An amendment or renewal is ignored if it has no effective date or no field the code recognizes.
- A field with no confidence score passes, and a low score on `outer_limit_months`,
  `renewal_term_months` or the notice periods is never checked.
- It treats an NDA as Terminated on its termination date. See decision 6.
