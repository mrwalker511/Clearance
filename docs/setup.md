# Set up on Windows or Mac

Clearance runs on both. GitHub runs every test on both for each pull request.

## Install on Windows

In PowerShell:

```powershell
winget install -e --id Git.Git
winget install -e --id astral-sh.uv
winget install -e --id UB-Mannheim.TesseractOCR
```

The Tesseract installer does not add itself to PATH, the list of folders Windows searches for
programs. Add it for your account:

```powershell
$path = [Environment]::GetEnvironmentVariable("Path", "User")
[Environment]::SetEnvironmentVariable("Path", "$path;C:\Program Files\Tesseract-OCR", "User")
```

If you installed Tesseract just for your account, use the folder the installer showed. Close
PowerShell, open it again, then:

```powershell
uv tool install ocrmypdf
uv tool update-shell
```

Ghostscript is not needed. Our settings never call it.

## Install on Mac

```bash
brew install git uv tesseract ocrmypdf
```

Homebrew also installs Ghostscript (AGPL). Our settings never call it.

## Check it

Open a new terminal in this repo. The commands are the same on both:

```
tesseract --version
ocrmypdf --version
uv sync
uv run pytest -rs
```

No test should be skipped. A skipped test means Tesseract or OCRmyPDF was not found.

## Run it

Type each command on one line. Keep every output folder outside this repo: they hold NDA content.

```
uv run python -m clearance.ingest.inventory PDF_FOLDER inventory.csv
uv run python -m clearance.ingest.text inventory.csv TEXT_FOLDER
uv run python -m clearance.extract TEXT_FOLDER REGISTRY --pdf-folder PDF_FOLDER --base-url https://... --our-name "Example Corp"
uv run python -m clearance.sync REGISTRY OUTPUT
```

- Put quotes around any path with a space, such as `"C:\Clearance work\pdfs"`.
- Run all the steps for one set of files on one computer. Each step stores full file paths.
- For the local model, see `llama-setup.md`. Without a model, add `--no-model` to the extract
  command, and every record goes to review.

## Where to keep real NDAs

Keep the PDFs and every output folder inside `Desktop/NDAs`, for example:

- `Desktop/NDAs/pdfs`: the PDFs
- `Desktop/NDAs/work`: `inventory.csv`, the text folder, the registry and the sync output

The outputs hold NDA text too. `.claude/settings.json` stops Claude's file tools from opening
anything under `Desktop/NDAs`, on Windows or Mac. **It does not stop a script or command that opens
the files itself.** So run the steps on real NDAs yourself, never from a Claude session, and never
paste their output into one.

GitHub Copilot does not read that rule, and it sends what it reads to an online service. Never open
`Desktop/NDAs`, or a file from it, in an editor where Copilot is on. Copilot can be told to ignore
files only on its Business and Enterprise plans, and GitHub says that is not a security boundary.

On Windows, check whether OneDrive backs up your Desktop. If it does, everything in `Desktop/NDAs`
is copied to Microsoft's cloud. Turn that off for the Desktop first, unless Legal allows it.

## Termination and non-renewal letters

The extract command links a letter to an NDA only if the company has exactly one NDA. It writes the
letter to `REGISTRY/events/` and the NDA shows Needs Review until an attorney checks it.

To confirm a letter, compare the event file with the PDF, fix any value, and set
`review_status: Verified` in that file. If it is linked to the wrong NDA, change `nda_id` in the
event file and move its id to the `events` list of the right NDA.

Every other letter is listed in `REGISTRY/not_loaded.csv` with the reason. So is every amendment
and renewal. Each needs an event file made by hand. **Until then, a terminated NDA can still show
as Active.**
