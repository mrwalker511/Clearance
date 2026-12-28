# Clearance

An internal NDA registry. It answers whether we have a valid NDA with a company, what it covers,
and whether information we already shared is still protected.

**Read `CLAUDE.md` in the repo root before you change anything.** It holds the full rules, the
status tables and the user's decisions, and it applies to you too. If this file and `CLAUDE.md`
disagree, `CLAUDE.md` wins.

## Never break these

- Never open, request or paste real NDAs, or anything under `Desktop/NDAs`. Use the made-up files
  in `tests/fixtures/` only.
- Only the rules engine in `src/clearance/rules/` decides a status. AI only extracts fields.
- The program calls no external API. Its language model runs on this computer with `llama-server`.
  Never connect it to Copilot, GitHub Models or any other online service.
- Every extracted value needs a page number and an exact quote. Never loosen the quote check.
- Do not change `src/clearance/models/` without asking the user.
- Ask before adding a copyleft dependency (for example AGPL, such as PyMuPDF).

## How to work

- Build the smallest thing that does the job. Prefer plain functions and the standard library.
- Code must work on Windows and Mac. Always name the encoding when reading or writing text.
- Change only the folder the task is about, and its tests. `CLAUDE.md` lists what each one holds.
- Never skip or weaken a test to make it pass.

## Before you finish

```
uv sync
uv run ruff check
uv run ruff format --check
uv run pytest -rs
```

OCR tests are skipped if Tesseract or OCRmyPDF is missing. See `docs/setup.md`.
