# Tutorial: run the Expense Claim Checker

This guide takes you from a fresh clone to checking your first claim in the dashboard. It's written for Ubuntu (tested on 24.04). Everything goes through one script, `./claimchecker.sh`. Run it with no arguments to see its commands.

```
 your machine                                    Docker
 ┌───────────────────────────┐      ┌───────────────────────────────────────────────┐
 │ Ollama (GPU)              │◀─────│ app  FastAPI :8000 + Streamlit :8501 + ai/    │
 │  qwen2.5:3b               │      │   │ SQL: submit_bill(), record_decision()     │
 │  nomic-embed-text         │      │   ▼                                           │
 └───────────────────────────┘      │ db   PostgreSQL 16 + pgvector :5432           │
                                    └───────────────────────────────────────────────┘
```

There are two ways to run it:

| | Docker (the submission setup) | Local mode (no Docker) |
|---|---|---|
| Start | `./claimchecker.sh up` | `./claimchecker.sh local` |
| Needs | Docker, Ollama | conda (Anaconda/Miniconda), Ollama |
| Database | `db` container, port 5432 | conda PostgreSQL in `.local/`, port 5433 |
| Stop | `./claimchecker.sh down` | `./claimchecker.sh local-stop` |

Both give you the same dashboard at **http://localhost:8501**. If Docker isn't installed yet, use local mode to start working right away.

---

## Step 1 — Get the code

```bash
git clone https://github.com/Suriya4169/dummy_health
cd dummy_health
```
`.env` is created from `.env.example` the first time you run the script. The defaults work as they are, and the file holds no secrets.

## Step 2 — One-time setup

```bash
./claimchecker.sh setup
```
The script asks before every step that needs `sudo`:

1. **Install Docker** (Engine + compose plugin, from Docker's official apt repository) and add you to the `docker` group. **Log out and back in afterwards** so `docker` works without sudo. Until you do, the script falls back to `sudo docker`.
2. **Check Ollama is installed.** If it isn't, install it with `curl -fsSL https://ollama.com/install.sh | sh` and run setup again.
3. **Let containers reach Ollama.** By default Ollama only listens on `127.0.0.1`, which a container can't reach. The script adds a systemd drop-in (`/etc/systemd/system/ollama.service.d/10-claimchecker-host.conf`) with `OLLAMA_HOST=0.0.0.0` and restarts Ollama.
4. **Firewall.** If `ufw` is active, it blocks container → host traffic. The script adds one rule that allows only Docker's private networks (`172.16.0.0/12`) to reach port 11434. The rest of your LAN stays blocked.
5. **Pull the models** (`qwen2.5:3b` ≈ 1.9 GB, `nomic-embed-text` ≈ 270 MB) and check that the model actually answers.

Setup is safe to re-run; steps that are already done are skipped.

## Step 3 — Start

```bash
./claimchecker.sh up        # Docker
# or
./claimchecker.sh local     # no Docker
```
What happens:
1. **Checks Ollama**: whether it's running, the models are present, and **a real test generation succeeds**. If the model is stuck, the script offers to restart Ollama. If you say no, the app starts in **regex-only mode** (no LLM extraction or explanations) instead of hanging.
2. **Checks** that ports 8000 / 8501 / 5432 are free.
3. **Builds and starts** the `db` and `app` containers. The first build downloads base images and takes a few minutes.
4. **On first start, the app container**:
   - applies the schema and SQL functions
   - generates and loads the 50,000-row claim history
   - embeds the policy rules into pgvector
   - warms up the model
5. **Waits** until `/ready` responds, prints the URLs, and opens the dashboard.

When it finishes you'll see something like:
```
  ✓ ready: {"status":"ok","database":true,"ollama":true}
  ✓ Dashboard:  http://localhost:8501
  ✓ API docs:   http://localhost:8000/docs
```

## Step 4 — Use the dashboard

**Check a claim tab**
1. Pick an example from **Start from an example**, e.g. *"Brand-name beer (LLM catches it) → reject R10"*. The claim form and bill text fill in.
2. Click **Check claim**. The result panel shows:
   - **Decision banner**: approve / reject / needs more info, the rule number, and the engine's reason.
   - **🤖 Explanation**: a sentence from the local LLM based on the rule that decided the claim (only shown when the LLM is up).
   - **1 · Extracted bill**: the fields read from the bill, and whether the LLM helped ("LLM + regex") or regex was enough.
   - **2 · Database checks**: what PostgreSQL computed with `submit_bill()`. For meals, that's today's total against the ₹800 cap; for every bill, the duplicate check against earlier bills and the 50k history.
   - **3 · Policy cited**: the rule that decided the claim (⭐), plus the closest rules found by vector search, with similarity scores.
3. Click **Check claim** again on the same example. The second submission is rejected as a **duplicate (R06)**.
4. Try your own: type the bill text or upload a `.txt`/`.pdf` bill, then fill in the form. Hotels over ₹4,000/night need a *prior approval ref*; claims over ₹10,000 need a *manager note*.

**History tab:** every claim you've checked, filtered by employee and date, with approve/reject/needs-info totals and a chart of which rules fire.

**Policy & retrieval tab:** the full policy on the left. On the right, type a description (e.g. "taxi from office at 3 pm") and pick a category to see what the retrieval step would find.

## Step 5 — Use the API directly (optional)

Interactive docs: http://localhost:8000/docs. From the terminal:
```bash
curl -s localhost:8000/claims -H 'content-type: application/json' -d '{
  "form": {"employee_id":"E501","grade":"G3","trip_start":"2025-11-01","trip_end":"2025-11-05","submitted_on":"2025-11-06"},
  "bill_text": "Vendor: Spice Garden\nCategory: meal\nBill No: INV-1\nDate: 2025-11-02\nGSTIN: 29ABCDE1234F1Z5\nTotal: Rs 420.00\n"}'
```
The full endpoint list is in [docs/api_reference.md](docs/api_reference.md).

## Step 6 — Day to day

| I want to… | Command |
|---|---|
| See what's running and whether the LLM answers | `./claimchecker.sh status` |
| Follow the app logs (or the db's) | `./claimchecker.sh logs` · `./claimchecker.sh logs db` |
| Pick up code changes | `./claimchecker.sh up` again (it rebuilds) |
| Run lint + all tests (incl. database tests) | `./claimchecker.sh test` |
| Evaluate on dev only (while tuning) | `./claimchecker.sh eval --dev-only` |
| Evaluate on dev + sealed test, write predictions | `./claimchecker.sh eval` |
| Retrieval recall | `./claimchecker.sh eval --retrieval` |
| Stop (keeps data) | `./claimchecker.sh down` |
| Wipe the database and start fresh | `./claimchecker.sh reset` |

`test` and `eval` run inside a throwaway app container with your working copy mounted, so you don't need Python set up on your machine.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `permission denied ... docker.sock` | You haven't logged out and back in since setup added you to the `docker` group. Log out and in again (or reboot). |
| `ready: ... "ollama":false` with Docker, but Ollama works on the host | Ollama is listening on 127.0.0.1 only, or ufw is blocking it. Run `./claimchecker.sh setup` and accept the "listen address" and "firewall" steps. |
| `model does not answer (stuck runner)` | Run `sudo systemctl restart ollama`, then start again. We've seen the runner hang after long evaluation runs. |
| `port 8000 is already in use` | Another copy is running. Stop it with `./claimchecker.sh local-stop` or `./claimchecker.sh down`. |
| App not ready after 10 minutes | Run `./claimchecker.sh logs`. The first start loads 50k rows and builds the image, so give it a few minutes. |
| GPU out of memory | Close other GPU apps, or set `LLM_MODEL=qwen2.5:1.5b` in `.env` (then pull it with `ollama pull qwen2.5:1.5b`). |
| Results say "regex only" and there's no 🤖 explanation | The start command found the LLM unreachable or stuck and started in regex-only mode. Decisions are still correct for clean bills; fix Ollama and run the start command again to get messy-bill repair and explanations. |

## Where things live

| Folder | Owner | What's inside |
|---|---|---|
| `ai/` | Member 1 | extraction, retrieval (RAG), decision engine, prompts, schemas |
| `database/`, `data/` | Member 2 | schema + SQL functions, indexes, loader, queries; data generation + sealed split |
| `backend/`, `frontend/`, `evaluation/` | Member 3 | FastAPI, Streamlit, baselines + evaluation |

More detail: [docs/architecture.md](docs/architecture.md) · [docs/TEAM_SPLIT.md](docs/TEAM_SPLIT.md) · [docs/runbook.md](docs/runbook.md)
