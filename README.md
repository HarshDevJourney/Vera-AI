# Vera Bot

A WhatsApp merchant-assistant backend for the **magicpin AI Challenge**. Vera reads four context
layers (category, merchant, trigger, customer) and decides **whether**, **what** and **when** to
message a merchant or their customers, then handles the replies.

**Developer:** Harsh

## How it works

```mermaid
flowchart LR
    subgraph tick["POST /v1/tick"]
        T[available triggers] --> S[select<br/>resolve contexts + gates + cap]
        S --> R[Reasoner<br/>pick signal / lever / CTA]
        R --> W[Writer<br/>draft message]
        W --> G{Guards}
        G -- fail --> RW[retry once<br/>with hint]
        RW --> G2{Guards}
        G2 -- fail --> F[template fallback]
        G -- pass --> A[Action]
        G2 -- pass --> A
        F --> A
    end
    subgraph reply["POST /v1/reply"]
        M[inbound message] --> I[regex intent classifier]
        I --> D[auto-reply / hard-no / later<br/>deterministic]
        I --> L[explicit-yes / off-topic / engaged<br/>LLM responder]
    end
```

* **Gating** (`core/gating.py`): expiry, suppression-key dedup, per-merchant 24 h cap, subscription
  state, auto-reply quarantine, open-conversation check, customer consent.
* **Guards** (`core/guards.py`): no URLs, no category-taboo words, valid CTA shape, no verbatim
  repeats, no invented prices, must cite a real fact, customer-facing messages address the customer.
* **Resilience**: every LLM stage can fail; the composer falls back to deterministic per-trigger
  templates so the bot never goes silent. LLM calls retry on rate limits across a fallback model chain.

## Project layout

```
.
├── bot/                      # the deployable package (Docker build context)
│   ├── app.py                # FastAPI app factory  ->  uvicorn bot.app:app
│   ├── config.py             # Settings from env vars (no secrets in code)
│   ├── logging_config.py     # JSON logging
│   ├── api/                  # HTTP layer (thin handlers)
│   │   ├── context.py  tick.py  reply.py  health.py  meta.py
│   │   ├── debug.py          # /v1/debug/*, only if ENABLE_DEBUG_ENDPOINTS=true
│   │   └── deps.py           # store singletons as FastAPI dependencies
│   └── core/                 # business logic, no HTTP knowledge
│       ├── composer.py reasoner.py writer.py responder.py fallback.py
│       ├── gating.py guards.py intent.py llm.py
│       ├── context.py        # resolves the 4 context layers
│       ├── store.py          # versioned context store
│       ├── conversation.py   # conversation FSM + rate/suppression/quarantine ledgers
│       ├── slimming.py  constants.py  schemas.py  utils.py
│       └── prompts/          # system prompts + trigger framings
├── tests/                    # pytest suite (no network, no API key needed)
├── scripts/                  # smoke_api.py (running server), smoke_llm.py (real LLM)
├── dataset/                  # seed data + generate_dataset.py
├── docs/                     # challenge briefs and design notes
├── render.yaml  pyproject.toml  requirements-dev.txt  .env.example
```

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env            # then put your GROQ_API_KEY in .env
uvicorn bot.app:app --port 8080 --reload
```

Without an API key the bot still runs, using template fallbacks only (a warning is logged).

```bash
python scripts/smoke_api.py tick      # proactive messages for several triggers
python scripts/smoke_api.py reply     # walk the reply state machine
python scripts/smoke_llm.py           # pipeline against a real LLM (needs a key)
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/context` | Push a versioned context (`category` / `merchant` / `customer` / `trigger`). Stale versions get `409`. |
| POST | `/v1/tick` | Given available trigger ids, return the actions (messages) to send now. |
| POST | `/v1/reply` | Given an inbound message, return `send`, `wait` or `end`. |
| GET | `/v1/healthz` | Liveness, uptime, loaded context counts, LLM configured flag. |
| GET | `/v1/metadata` | Bot identity (team, developer, model, approach, version). |
| POST | `/v1/teardown` | Clear all state. |

## Configuration

All settings are environment variables (see `.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` / `GEMINI_API_KEY` | *(none)* | LLM credentials. **Never commit these.** |
| `LLM_MODEL`, `LLM_MODEL_REASONER/WRITER/RESPONDER` | `groq/openai/gpt-oss-20b` | Model per stage. |
| `LLM_ALLOW_70B` | `false` | 70b models are mapped to 8b on the free tier unless `true`. |
| `LLM_FALLBACK_MODELS` | `groq/openai/gpt-oss-120b` | Tried on rate-limit/timeouts (Groq models). |
| `DEVELOPER_NAME` / `TEAM_NAME` | `Harsh` | Reported by `/v1/metadata`. |
| `MAX_ACTIONS_PER_TICK` | `3` | Cap on messages composed per tick. |
| `MAX_OUTBOUND_PER_MERCHANT_24H` | `2` | Per-merchant send cap. |
| `SUPPRESSION_WINDOW_HOURS` | `48` | Dedup window (`research_digest`: 168). |
| `AUTO_REPLY_QUARANTINE_HOURS` | `6` | Quiet period after repeated auto-replies. |
| `ENABLE_DEBUG_ENDPOINTS` | `false` | Mounts `/v1/debug/*`. Keep off in production. |

## Tests and quality

```bash
pytest          # 100+ tests, ~4 s, fully offline
ruff check .
```

## Deployment (Render)

`render.yaml` builds `bot/Dockerfile`. Set `GROQ_API_KEY` in the Render dashboard. The service runs a
**single worker on purpose**: context and conversation state is held in memory, so restarts or extra
workers lose/split state. Move it to Redis or a database before scaling out.

## Security note

API keys are read only from the environment. The repository must never contain a real key;
`tests/test_config.py` scans the source tree for key-shaped strings to prevent regressions.
