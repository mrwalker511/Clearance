# Run the local model

`llama-server` runs the language model on your computer. Extraction sends NDA text to it and
nowhere else. Steps 1 to 5 are for an Apple Silicon Mac with 32 GB of memory. For Windows, see
"Windows with Gemma" below, then steps 4 and 5.

## 1. Install

```bash
brew install llama.cpp
llama-server --version
```

## 2. Pick a model

GGUF is the file format llama.cpp loads. Quantization shrinks a model by storing its numbers with
fewer bits. Q4_K_M uses about 4 bits and loses little accuracy.

| Model | Quantization | File size | When to use it |
| --- | --- | --- | --- |
| **`ggml-org/Qwen3.6-35B-A3B-GGUF`** | Q4_K_M | 20.5 GB | Start here. Only part of the model runs for each word, so it is fast for its size. |
| `ggml-org/Qwen3.8-27B-GGUF` | Q4_K_M | 19.4 GB | Newer. The whole model runs for each word, so expect it to be slower. Compare its accuracy. |
| `ggml-org/Qwen3.5-4B-GGUF` | Q4_K_M | 3.0 GB | Only to check that the setup works. Don't use it for real extraction. |

All three are Apache 2.0. Sizes were checked in December 2026. This is a starting point, not a
decision: choose by accuracy on your hand-labelled test set.

**Memory is tight.** By default macOS lets the GPU use only part of the memory, roughly 21 to 24 GB
on a 32 GB Mac. A 20.5 GB model just fits, so close heavy apps first.

## 3. Start the server

The first run downloads the model. No NDA text is involved.

```bash
llama-server -hf ggml-org/Qwen3.6-35B-A3B-GGUF:Q4_K_M \
  --host 127.0.0.1 --port 8080 \
  --ctx-size 16384 --parallel 1 --no-mmproj
```

- `--host 127.0.0.1` means only this Mac can reach the server.
- `--ctx-size 16384` is the space for the NDA plus the answer, about 20 pages. If a long NDA fails
  with an error about context size, raise it. That uses more memory.
- `--parallel 1` gives all of that space to one NDA at a time.
- `--no-mmproj` skips the image-reading part of the model, which we don't use.

After the first download, add `--offline` so the server can't use the network to fetch models.

## 4. Check it

```bash
curl http://127.0.0.1:8080/health
```

It should answer `{"status":"ok"}`. In the startup log, look for `Metal`, which means the GPU is in
use, and `recommendedMaxWorkingSetSize`, which is your Mac's real GPU memory limit.

## 5. Settings

| Environment variable | Default | Notes |
| --- | --- | --- |
| `CLEARANCE_LLM_URL` | `http://127.0.0.1:8080` | Any address that is not this machine is refused. |
| `CLEARANCE_LLM_MODEL` | `local` | Ignored by a server that runs one model. |

Score thresholds are in `src/clearance/extract/config.py`. Change them after measuring accuracy on
your test set.

## Windows with Gemma

Not tested on a real Windows PC yet. In PowerShell:

```powershell
winget install llama.cpp
```

Open a new PowerShell window. Use one of these, on one line each.

If you already have Gemma as a `.gguf` file:

```powershell
llama-server -m "C:\path\to\gemma.gguf" --host 127.0.0.1 --port 8080 --ctx-size 16384 --parallel 1
```

If not, this downloads it first. No NDA text is involved:

```powershell
llama-server -hf ggml-org/gemma-4-26B-A4B-it-GGUF:Q4_0 --host 127.0.0.1 --port 8080 --ctx-size 16384 --parallel 1 --no-mmproj
```

| Model | File size | When to use it |
| --- | --- | --- |
| `ggml-org/gemma-4-26B-A4B-it-GGUF` | 14.6 GB (Q4_0) | Start here with 32 GB of memory. Only part of the model runs for each word. |
| `ggml-org/gemma-4-E4B-it-GGUF` | 4.6 GB (Q4_0) | If the first is too slow or runs out of memory. Expect more mistakes. |

Both are Apache 2.0. Sizes were checked in December 2026. Compare accuracy on your labelled test
set before you trust either.

- The startup log names the graphics card if one is in use. If it names none, the model runs on the
  processor, which is slower but works.
- In PowerShell, set a variable from step 5 with `$env:CLEARANCE_LLM_URL = "http://127.0.0.1:8080"`.
- Give the server an instruction-tuned model (the name has `it`). An embedding model can't fill in
  fields, and nothing here uses one.

## If something goes wrong

| Problem | Fix |
| --- | --- |
| `llama-server is not running` | Start it (step 3) and wait for the health check to answer. |
| The computer slows down, or the server stops while loading | Close apps, then try `--ctx-size 8192`. Next, try a 3-bit version of the same model. |
| `the model stopped early: length` | The answer was cut off. Raise `LLM_MAX_TOKENS` in the config, and `--ctx-size` if needed. |
| Many quotes are rejected | The model is not copying the text exactly. Try another model. Never loosen the quote check. |
