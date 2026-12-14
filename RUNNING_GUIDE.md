# Running Guide

## 1. Requirements
- Python 3.11 – 3.14
- A free Groq API key: https://console.groq.com/keys

## 2. Setup (once)
```
cd magicpin-main
python -m venv .venv
# Windows:   .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
```
Create your env file:
```
# Windows:   copy .env.example .env
# Mac/Linux: cp .env.example .env
```
Open `.env` and set `GROQ_API_KEY=your_new_key`. Never share or commit `.env`.

## 3. Check everything works (no network or key needed)
```
python -m pytest -q
```

## 4. Start the bot (Terminal 1, from the project root)
```
uvicorn bot.app:app --port 8080 --workers 1
```
Verify: open http://localhost:8080/v1/healthz — it should show `"status":"ok"`.
Keep `--workers 1`: conversation state is kept in memory.

## 5. Run the judge simulator (Terminal 2, same folder, venv active)
```
python judge_simulator.py
```
It reads the key from `GROQ_API_KEY` (or `JUDGE_LLM_API_KEY`) in `.env`.
Optional overrides: `BOT_URL`, `JUDGE_LLM_PROVIDER`, `JUDGE_LLM_MODEL`.

## 6. Quick smoke tests (no judge LLM needed)
```
python scripts/smoke_api.py tick  --base-url http://localhost:8080
python scripts/smoke_api.py reply --base-url http://localhost:8080
```

## Troubleshooting
| Symptom | Fix |
|---|---|
| `litellm not available` in bot log | `pip install -r requirements-dev.txt` (old litellm 1.51.3 breaks on Python 3.13+) |
| Simulator: connection refused | Bot not running, or not on port 8080 |
| Simulator: LLM HTTP 403 / 401 | Key revoked or wrong; make a new one and put it in `.env` |
| Simulator: LLM HTTP 400/404 | Model retired by Groq (llama-3.x and gemma2 were shut down Aug 2026); default is now `openai/gpt-oss-120b`, or set `JUDGE_LLM_MODEL` |
| Bot replies say "LLM unavailable" | `GROQ_API_KEY` missing in `.env`, or rate-limited (free tier) |
| `ModuleNotFoundError` | venv not activated |

## Run with Docker (alternative)
Requires Docker Desktop. No Python install needed.
```
cp .env.example .env            # Windows: copy .env.example .env  -> then add GROQ_API_KEY
docker compose up --build       # starts the bot on http://localhost:8080
```
Check: http://localhost:8080/v1/healthz

Run the judge simulator against it, either:
- in Docker (second terminal): `docker compose --profile judge run --rm judge`
- or on your machine: `python judge_simulator.py` (needs only Python 3, no pip packages besides optional python-dotenv)

Stop: `docker compose down`. After editing code, re-run with `--build`.

## Simulator notes
- The simulator resets the bot (`/v1/teardown`) at the start of each run, so you can re-run it without restarting the bot.
- It sends `now=2026-04-26T10:35:00Z` on ticks, because the seed data is dated April 2026 (with the real clock almost every trigger is "expired"). Use `SIM_NOW=real` to override.
- Pick a scenario with `TEST_SCENARIO` = `all` (default), `phase2_short` (tick + scoring), `full_evaluation` (all 25 triggers scored).
- No Groq key? Run a local Ollama and use `JUDGE_LLM_PROVIDER=ollama`.

## Models
Groq retired llama-3.1-8b-instant and llama-3.3-70b-versatile (Aug 2026). The bot now defaults to `groq/openai/gpt-oss-20b` (fallback `groq/openai/gpt-oss-120b`); retired names left in an old `.env` are mapped automatically. Update `LLM_MODEL` in your `.env` to `groq/openai/gpt-oss-20b`.
