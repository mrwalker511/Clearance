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
- For the local model, see `llama-setup.md`. It covers Mac only so far. Without a model, add
  `--no-model` to the extract command, and every record goes to review.
