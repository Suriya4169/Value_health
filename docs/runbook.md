# Runbook

## One-time host setup (Linux)

1. **Docker Engine + compose plugin:** follow https://docs.docker.com/engine/install/ubuntu/, then add yourself to the `docker` group with `sudo usermod -aG docker $USER` and log in again.
2. **Ollama models:**
   ```bash
   ollama pull qwen2.5:3b
   ollama pull nomic-embed-text
   ```
3. **Let containers reach Ollama.** Ollama listens on `127.0.0.1` by default, which a container can't reach. Make it listen on all interfaces:
   ```bash
   sudo systemctl edit ollama   # add the two lines below, save
   # [Service]
   # Environment="OLLAMA_HOST=0.0.0.0"
   sudo systemctl restart ollama
   ```
   Port 11434 is then reachable from your LAN, so block it with a firewall rule if you're on a shared network.

## Run

```bash
cp .env.example .env
docker compose up --build        # db first (healthcheck), then app loads data, indexes the policy, and starts
```
- Dashboard: http://localhost:8501 · API docs: http://localhost:8000/docs
- Readiness: `curl localhost:8000/ready` → `{"status":"ok","database":true,"ollama":true}`. If it says `degraded`, Ollama isn't reachable; see Troubleshooting.

## Day-to-day

| Task (from repo root; the Makefile sets `PYTHONPATH=.`) | Command |
|---|---|
| Tests (DB tests need `DATABASE_URL`) | `make test` |
| Lint | `make lint` |
| Eval, dev only (use while tuning) | `python -m evaluation.evaluate --dev-only --extractor hybrid` |
| Eval incl. sealed test + predictions file | `make eval` |
| Extraction robustness on messy generated claims | `python -m evaluation.evaluate --dev-only --scaled 120 --extractor hybrid` |
| Retrieval recall | `make eval-retrieval` |
| Re-index policy after editing `policy/policy.md` | `docker compose restart app` (or `python -m ai.retriever index`) |
| Query plans | `make explain` |
| psql into the db container | `docker compose exec db psql -U claims claims` |
| Reset everything | `docker compose down -v` (deletes the volume) |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/ready` shows `ollama: false` inside Docker but `curl localhost:11434` works on the host | `OLLAMA_HOST=0.0.0.0` is not set (step 3), or a firewall is blocking the docker bridge. |
| First claim is slow (~10 s) | The model was loading. Startup (`python -m ai.llm`) warms it up, but Ollama unloads idle models after 5 minutes. |
| `function submit_bill does not exist` | `python -m database.load_data` did not finish in the app container. Check `docker compose logs app`. |
| Every LLM call times out after `OLLAMA_TIMEOUT`, GPU idle, `llama-server` at high CPU | The Ollama runner is wedged (seen once during a long eval run on Ollama 0.40.18). `sudo systemctl restart ollama`. Claims keep being decided with regex fallback meanwhile. |
| GPU out of memory | qwen2.5:3b needs about 2.5 GB of VRAM. Close other GPU apps, or set `LLM_MODEL=qwen2.5:1.5b` in `.env`. |
