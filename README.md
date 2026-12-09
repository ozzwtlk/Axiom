# AXIOM

AXIOM turns dense physics and math PDFs, including scans, into an interactive browser reader. Read at three levels (Fast Track, Standard, Deep Dive), jump between equations and figures, and open the original scan from any passage. Study with graduated hints, cross-checked solutions, quizzes, interactive diagrams, and Anki decks.

## Quick start: one PC, no local model or separate server

Run AXIOM on your own PC and use **Claude Code** for AI processing. No GPU, model download, Docker, Raspberry Pi, or separate worker is needed. AXIOM itself runs a small web app on `localhost`; keep its terminal open while using it. You need internet access and a Claude account with a plan that supports Claude Code. This route uses your Claude subscription, not API credits.

### 1. Install the prerequisites

- **Windows:** Run `wsl --install -d Ubuntu` in an administrator PowerShell. Restart if prompted, open **Ubuntu**, and run the rest of the commands there, not in PowerShell. Keep the checkout in your Ubuntu home directory (`~`).
- **Linux:** Use a terminal directly. On Ubuntu (including WSL), install Git and curl with `sudo apt update && sudo apt install -y git curl ca-certificates`.
- Install [Node.js](https://nodejs.org/en/download) **24 LTS or 26**, [uv](https://docs.astral.sh/uv/getting-started/installation/), and the [Claude Code CLI](https://code.claude.com/docs/en/setup) in the same environment. Open a new terminal if an installer changed your `PATH`.

```bash
npm install -g pnpm@12
claude auth login
claude auth status
```

Sign in with your Claude account when prompted. Confirm you are logged in before continuing.

### 2. Download, build, and start AXIOM

Run these commands in Bash (Ubuntu on Windows). If you received an up-to-date copy of the project instead of cloning, open its root directory and start at `uv python install 3.13`.

```bash
cd ~
git clone https://github.com/ozzwtlk/Axiom.git
cd Axiom

uv python install 3.13
(cd frontend && pnpm install --frozen-lockfile && pnpm build)
(cd backend/tools && pnpm install --frozen-lockfile)
cd backend
uv sync --locked --python 3.13
uv run axiom serve --role all --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser (your normal Windows browser works with WSL). `--role all` runs the reader and job queue together on your PC. Do not use `--role server` or `setup-worker` for this setup. No authentication is required for the local web app; keep it bound to `127.0.0.1`.

Press **Ctrl+C** to stop. Next time, open a terminal in `Axiom/backend` and rerun the `uv run axiom serve ...` command above. Your PDFs, processed text, model cache, and queued jobs are kept in `Axiom/data/`. Back up that folder if you want to keep your library.

### 3. Process your first chapter

1. Open **AI models** in AXIOM. Confirm **Claude Code · Sonnet** says **ready**. **Local model** showing **unavailable** is expected. If Claude is unavailable, check `command -v claude` and `claude auth status` in the same terminal environment, then restart AXIOM.
2. Under **Who does what**, select **Claude Code · Sonnet** for the tasks you want to use, including **Anki study decks** and any interactive study tools. To make the whole app use Claude by default, select it in every row. Set **Automatic diagrams while a book is processed** to **Off** to save quota on your first run. You can leave the cloud **Auto** toggle off: explicit choices still use Claude, and **Auto** alone leaves bulk tasks on the local model.
3. Go to the library, click **Add a PDF**, and open the book. Start with a short chapter from a PDF with a usable outline or a searchable table of contents. Tick **process** next to one chapter. In **Process chapters → Model**, select **Claude Sonnet (subscription)** instead of **Qwen**. Keep **Balanced** and leave **Process in parallel** unchecked for the first run. Click **Process 1 chapter**. The model picked here takes precedence for this run; if you later want per-task routing instead, choose **As in AI model settings** and set *Transcribing the scan*, *Rewriting sections (3 levels)*, *Section summaries*, and *Faithfulness checks* explicitly.
4. Check **Jobs** for progress or errors. Sections become readable as they finish rewriting. If a section ends up **Partial**, open the book's **Quality check** panel to see what needs another pass.

**Quota and privacy:** Claude receives relevant passages and scan crops. Start small: a chapter can take hundreds of calls, and Claude's plan limits may kick in before AXIOM's own caps (default 4,000 bulk and 300 other calls per model per day). The UI may mention falling back to Qwen, but AXIOM cannot do that when Qwen isn't running. If you hit a limit, wait for it to reset, then reprocess the partial or failed chapter with Claude; completed work and cached responses can be reused. PDF import and reading already-processed books don't require a model. The optional vision fallback for **Re-read outline** does require a local model; without one AXIOM can still use the PDF outline or match a printed contents table from the text layer.

## Other model and deployment options

| Model | Reads scan crops in AXIOM? | Setup |
| --- | --- | --- |
| Claude Code | Yes | Sign in with `claude auth login`. A single subscription can handle both transcription and text tasks. |
| Codex | No | Install the Codex CLI and run `codex login`. Use it for text tasks; pair it with Claude Code, a vision API, or Qwen for transcription. |
| Antigravity | No | Install `agy`, sign in, and check `agy models`. AXIOM lists the available model variants, including individual Gemini variants. |
| Anthropic / OpenAI API | Yes | Set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` in the shell **before** starting AXIOM, then explicitly select the API model. This is separate from subscriptions, billed per token, and subject to AXIOM's per-book call budget. |
| Local Qwen | Yes | Optional Linux x86-64/Vulkan setup: run `./scripts/install-local-llm.sh` from the repo root (about 37 GB), then `./axiom`. The launcher starts Qwen4 and AXIOM; `./axiom stop`, `status`, and `logs` manage them. |

For a shared library on an always-on machine, see [Server + computing machines](docs/DEPLOY.md). That setup is optional and unrelated to the single-PC instructions above.

## Reading and studying

- Switch between **Fast Track**, **Standard**, and **Deep Dive** with `1` / `2` / `3`. Select text to **Ask AI**, or click a source chip to compare the text or equation with the original scan. Reading progress is tracked per browser.
- Try **exercise-first practice**, graduated hints, answer checking, and independently generated worked solutions. Use **Test yourself** after a section or take a chapter exam.
- Generate **Anki study decks** from verified sections. Download `.apkg` (includes figure crops) or `.txt`, or push to a running Anki instance with AnkiConnect.
- Rename a book with **Edit title**, review processing in **Jobs**, and use **Quality check** to recheck or repair partial sections. AI explanations can still make mistakes; check important results against the source.

## Development

From the repository root, after installing dependencies:

```bash
(cd backend && uv run pytest -q)
(cd frontend && pnpm test)
```

To work on the UI, run `pnpm dev` in `frontend/` with the backend running on port 8000, then open [http://localhost:5173](http://localhost:5173). See [Architecture](docs/ARCHITECTURE.md) for the pipeline and API and [Status](docs/STATUS.md) for benchmark results and limitations of the tested runs.
