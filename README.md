# Clearance

Clearance is an internal NDA registry. It answers three questions about a company:

1. Do we have a valid NDA with them?
2. What does it cover?
3. Is information we already shared still protected?

It runs on your own computer and sends NDA text to no outside service. A local language model helps
read the PDFs, but **AI never decides a status**. Fixed rules do that, and every answer shows the
rule, the dates and the reason.

## How it works

| Step | Command | What it does |
| --- | --- | --- |
| 1. List | `clearance.ingest.inventory` | Lists every PDF in a folder and finds exact duplicates |
| 2. Read | `clearance.ingest.text` | Pulls out the text, using OCR (reading words from an image) on scans |
| 3. Extract | `clearance.extract` | Writes one Markdown file per NDA, with a page and exact quote for each value |
| 4. Review | A person, in a text editor | Checks unsure values against the PDF |
| 5. Ask | `clearance.ask` | Answers for one company, with the reason |
| 6. Export | `clearance.sync` | Works out each status and writes CSV files to import into SharePoint by hand |

## Try it with made-up data

You need Git and [uv](https://docs.astral.sh/uv/), which installs Python and the packages for you.
Run this in the repo folder:

```
uv sync
uv run python -m clearance.ask tests/fixtures "Acme Robotics" --as-of 2024-06-30
```

The answer is Active: Acme Robotics is a made-up subsidiary covered by its parent's NDA. Try "Globex"
or "Hooli Labs" next.

## Use it on real NDAs

**Run these steps yourself, never from an AI session, and never paste the output into one.** Keep
the PDFs and all output in `Desktop/NDAs`, outside this repo. On Windows, first check that OneDrive
is not backing up your Desktop. See [where to keep real NDAs](docs/setup.md#where-to-keep-real-ndas).

### Before you start

1. Install the OCR tools: [docs/setup.md](docs/setup.md).
2. Start the local model: [docs/llama-setup.md](docs/llama-setup.md). To go without it, add
   `--no-model` in step 3. Every record then goes to review.
3. Make the folders `Desktop/NDAs/pdfs` and `Desktop/NDAs/work/registry`, and put the PDFs in `pdfs`.
4. Create `counterparties.yaml` in the `registry` folder. List every company you know, including
   subsidiaries with no NDA. An NDA with a company that is not listed can't be loaded.

```yaml
counterparties:
  - {id: C1, legal_name: Acme Corporation}
  - {id: C2, legal_name: Acme Robotics LLC, parent_id: C1, relationship_status: Confirmed}
aliases:
  - {counterparty_id: C1, alias: Acme Widgets, alias_type: Former name}
```

- `relationship_status` is `Confirmed` or `Unknown`. An unconfirmed parent's NDA is never used.
- `alias_type` is `Former name`, `DBA`, `Spelling` or `Acquired entity`.
- With no aliases, write `aliases: []`.

### Run the steps

Run these in the repo folder, each on one line. They use Mac paths. In Windows PowerShell, use
`$HOME\Desktop\NDAs\...` in place of `~/Desktop/NDAs/...`. Put quotes around a path with a space.

**1. List the PDFs**

```
uv run python -m clearance.ingest.inventory ~/Desktop/NDAs/pdfs ~/Desktop/NDAs/work/inventory.csv
```

**2. Read the text**

```
uv run python -m clearance.ingest.text ~/Desktop/NDAs/work/inventory.csv ~/Desktop/NDAs/work/text
```

A PDF that can't be read is printed as `FAILED`. The rest carry on.

**3. Extract the fields**

```
uv run python -m clearance.extract ~/Desktop/NDAs/work/text ~/Desktop/NDAs/work/registry --pdf-folder ~/Desktop/NDAs/pdfs --base-url https://YOUR-SHAREPOINT-FOLDER --our-name "Example Corp"
```

- `--base-url` is the SharePoint address of the folder that holds the same PDFs.
- `--our-name` is our company's name. Repeat it for each name we sign under.

The `registry` folder now also holds:

| File | What it is |
| --- | --- |
| `ndas/` | One file per NDA |
| `events/` | Termination and non-renewal letters it could link to an NDA |
| `review_tasks.csv` | Values a person must check, and why |
| `not_loaded.csv` | Files with no record, and why |

**4. Review**

- Open each NDA in `review_tasks.csv` next to its PDF. If you change a value, change its page and
  quote under `evidence` too. The quote must match the page text, or the file won't load.
- When the whole record is right, set `review_status: Verified`. This accepts every low-confidence
  value in that file, so check them all first.
- Each event file has its own `review_status`. Verifying the NDA does not cover its events.
- Work through `not_loaded.csv`. **Amendments, renewals and letters listed there need an event file
  made by hand. Until then, a terminated NDA can still show as Active.** Copy the layout of
  [this example](tests/fixtures/events/E1-globex-amendment.md), and add the event's id to the
  `events` list in the NDA's file.

**5. Ask about a company**

See [below](#ask-about-one-company).

**6. Export**

```
uv run python -m clearance.sync ~/Desktop/NDAs/work/registry ~/Desktop/NDAs/work/output --dry-run
uv run python -m clearance.sync ~/Desktop/NDAs/work/registry ~/Desktop/NDAs/work/output
```

The first command only prints what changed. The second writes the files. Add `--as-of 2026-12-31`
to work out statuses for another day. Then follow [docs/sharepoint-setup.md](docs/sharepoint-setup.md)
to import them.

`review_queue.csv` in the output is the up-to-date list of what still needs review. `review_tasks.csv`
only grows, and does not drop items you have fixed.

A status is only true for its `status_as_of` date, so export again regularly.

### Add new PDFs later

Put them in `pdfs` and run steps 1 to 4 again, then export. Finished files are skipped, and your edits are kept.

## Ask about one company

This needs only the `registry` folder, so you can use it as soon as step 4 is done:

```
uv run python -m clearance.ask ~/Desktop/NDAs/work/registry "Acme Robotics"
```

Add `--as-of 2026-12-31` for another day. To try it on the made-up data, use `tests/fixtures` as the
registry.

- The first result is the answer. Any other NDAs are listed below it.
- Each result shows the status, reason, dates, purpose, direction and a link to the PDF.
- The name must match a legal name or alias. Capitals, punctuation and endings like "Inc." don't
  matter. If the answer is Unknown, check the spelling before you decide there is no NDA.

Use this command, not `ndas.csv`, for a subsidiary or a company with several NDAs. The CSV gives the
status of each NDA on its own.

## Read the answer

**Sharing status: can we share under this NDA?**

| Status | Meaning |
| --- | --- |
| Active | In force on that date. Read any warning: some one-way NDAs don't protect what we share |
| Not Yet Effective | Signed, but the start date is still ahead |
| Expired | Ended on its own |
| Terminated | Ended by notice |
| Needs Review | Something is missing, unsure or unconfirmed. Treat it as "ask an attorney", not as a yes |
| Unknown | No NDA on file for that name |

**Protection status: is what we already shared still protected?**

| Status | Meaning |
| --- | --- |
| Protected | Still covered |
| Depends on disclosure date | Covered only if shared on or after the date shown |
| Lapsed | No longer covered |
| Needs Review | Can't be decided yet |

The rule, such as `A7 / B3`, says how the status was decided. The CSV calls it `rule_fired`. Tables A
and B in [CLAUDE.md](CLAUDE.md) explain each one.

## Common problems

| Message | Fix |
| --- | --- |
| `ocrmypdf was not found` or `tesseract was not found` | Install it, then open a new terminal. See [docs/setup.md](docs/setup.md) |
| `llama-server is not running` | Start it, then run step 3 again. See [docs/llama-setup.md](docs/llama-setup.md) |
| `can't tell which company this NDA is with` | Add the company or alias to `counterparties.yaml`, then run step 3 again |
| `quote not found on page N` | Copy the quote exactly from that page's text in the same file |
| `Fix these first` | Fix each file listed. One bad file stops the export and the ask command, so a notice can't be missed |

## Work on the code

```
uv run pytest -rs
uv run ruff check
uv run ruff format
```

Skipped tests mean the OCR tools are missing. GitHub runs the tests on Windows and Mac for each pull
request. Read [CLAUDE.md](CLAUDE.md) first: it holds the rules, the data model and the decisions made.

**Never commit a real NDA.** Only made-up examples belong in this repo.
