<div align="center">

# 🤖 Vera AI

**A WhatsApp merchant-assistant backend for the magicpin AI Challenge.**
Reads 4 contexts → decides *whether, what & when* to message → handles the replies.

![Python](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-106%20passing-brightgreen)

</div>

---

## 📖 About

**Vera** is an AI assistant that talks to merchants (restaurants, salons, gyms, dentists, pharmacies) on WhatsApp for [magicpin](https://magicpin.com). For every message it looks at four things: the **category**, the **merchant**, the **trigger** (why now?) and the **customer**. It then decides whether to reach out, writes a short, fact-based message, and handles the reply, including auto-replies, "not interested" and "later". If the LLM is down or a message breaks a rule, it falls back to safe templates, so it never goes silent.

---

## 🐳 Quick Start (Docker)

```bash
git clone https://github.com/HarshDevJourney/Vera-AI.git
cd Vera-AI

cp .env.example .env          # Windows: copy .env.example .env
```

Open `.env` and set your key → `GROQ_API_KEY=your_key` (free at [console.groq.com/keys](https://console.groq.com/keys)).

```bash
docker compose up --build
```

✅ Open **http://localhost:8080/v1/healthz** → you should see `"status":"ok"`
📖 Interactive API docs → **http://localhost:8080/docs**
🛑 Stop → `docker compose down`

> No key? The bot still runs, using template fallbacks only.

### 🧑‍⚖️ Run the judge simulator

In a **second terminal**:

```bash
docker compose --profile judge run --rm judge
```

| Scenario | Command flag |
|---|---|
| Everything (default) | `-e TEST_SCENARIO=all` |
| Tick + scoring | `-e TEST_SCENARIO=phase2_short` |
| All 25 triggers scored | `-e TEST_SCENARIO=full_evaluation` |

Example: `docker compose --profile judge run --rm -e TEST_SCENARIO=phase2_short judge`

---

## 🏗️ How It Works

**The big picture**

```mermaid
flowchart LR
    J["🧑‍⚖️ Judge / WhatsApp"] -->|"context · tick · reply"| B["⚡ Vera Bot<br/>FastAPI"]
    B <--> S[("🗄️ In-memory<br/>stores")]
    B -->|prompts| L["☁️ Groq LLM<br/>gpt-oss-20b"]
    L -.->|"fails / rate-limited"| F["📄 Template<br/>fallback"]
    F -.-> B
```

**Proactive messages** — `POST /v1/tick`

```mermaid
flowchart LR
    A["Triggers"] --> G{"🚦 Gates<br/>expiry · dedup · 24h cap<br/>consent · quarantine"}
    G -->|blocked| X["skip"]
    G -->|allowed| R["🧠 Reasoner<br/>signal + lever"]
    R --> W["✍️ Writer<br/>draft message"]
    W --> V{"🛡️ Guards<br/>no URLs · real facts<br/>no repeats"}
    V -->|pass| OK["✅ Action"]
    V -->|fail| RT["retry once<br/>with hint"]
    RT --> V2{"Guards"}
    V2 -->|pass| OK
    V2 -->|fail| T["📄 Template"] --> OK
```

**Handling replies** — `POST /v1/reply`

```mermaid
flowchart TD
    M["💬 Inbound message"] --> I{"Intent?<br/>(regex classifier)"}
    I -->|"hard no"| E1["⛔ End"]
    I -->|later| W1["⏳ Wait 30 min"]
    I -->|"auto-reply"| AR["Probe once → wait 4h<br/>→ end + quarantine"]
    I -->|yes| Y["🚀 Action mode (LLM)"]
    I -->|"off-topic"| O["↩️ One redirect, then end"]
    I -->|engaged| L["🤖 LLM answer"]
```

---

## 📡 API

Typical flow: **push context** → **tick** (bot sends messages) → **reply** (merchant answers, bot responds).

| Route | What it does | You send → You get |
|---|---|---|
| `POST /v1/context` | Loads data the bot needs: categories, merchants, customers, triggers. Each item is versioned, so older versions are rejected. | `scope`, `context_id`, `version`, `payload` → `accepted` + `ack_id` (or `409` if stale) |
| `POST /v1/tick` | Called on a schedule. The bot checks which triggers are allowed to send, writes the messages and starts conversations (max 3 per tick). | `now`, `available_triggers` → list of `actions` (message `body`, `cta`, `conversation_id`) |
| `POST /v1/reply` | Called when a merchant or customer answers. The bot decides what to do next. | `conversation_id`, `message` → `send` (with text), `wait` (with seconds) or `end` |
| `GET /v1/healthz` | Health check for Docker and Render. | → `status`, `uptime_seconds`, `contexts_loaded`, LLM `configured` |
| `GET /v1/metadata` | Who built the bot and how it works. | → developer, model, approach, version |
| `POST /v1/teardown` | Wipes all contexts and conversations. Handy between test runs. | → `{"ok": true}` |

---

## ⚙️ Config (`.env`)

| Variable | Default | |
|---|---|---|
| `GROQ_API_KEY` | – | 🔑 **Required** for LLM replies |
| `LLM_MODEL` | `groq/openai/gpt-oss-20b` | Model for all stages |
| `LLM_FALLBACK_MODELS` | `groq/openai/gpt-oss-120b` | Used on rate limits |
| `MAX_ACTIONS_PER_TICK` | `3` | Messages per tick |
| `MAX_OUTBOUND_PER_MERCHANT_24H` | `2` | Per-merchant cap |
| `ENABLE_DEBUG_ENDPOINTS` | `false` | Keep off in production |

---

<details>
<summary><b>💻 Run without Docker</b></summary>

<br>

Python 3.11 – 3.14.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env             # add GROQ_API_KEY
uvicorn bot.app:app --port 8080 --workers 1
```

```bash
pytest                                                    # 106 tests, offline
python scripts/smoke_api.py tick  --base-url http://localhost:8080
python scripts/smoke_api.py reply --base-url http://localhost:8080
python judge_simulator.py                                 # needs the bot running
```

</details>

<details>
<summary><b>🗂️ Project structure</b></summary>

<br>

```
Vera-AI/
├── bot/
│   ├── app.py              # FastAPI entry point
│   ├── config.py           # settings from env vars
│   ├── api/                # HTTP layer: tick, reply, context, health, meta
│   └── core/               # logic: reasoner, writer, composer, guards,
│       │                   #        gating, intent, llm, stores
│       └── prompts/        # system prompts
├── tests/                  # offline pytest suite
├── scripts/                # smoke tests
├── dataset/                # seed data + generator
├── docs/                   # challenge briefs
├── judge_simulator.py      # LLM-powered scorer
├── docker-compose.yml
└── render.yaml             # Render deploy
```

</details>

---

## 🩺 Troubleshooting

| Problem | Fix |
|---|---|
| Replies say *"LLM unavailable"* | `GROQ_API_KEY` missing in `.env`, or free-tier rate limit |
| Judge: *connection refused* | Bot isn't running on port 8080 |
| Judge: *LLM 401 / 403* | Key revoked or wrong → create a new one |
| Port 8080 already in use | Change `"8080:8080"` to `"8081:8080"` in `docker-compose.yml` |
| Changed code, nothing happened | Re-run with `--build` |

> ⚠️ State is kept **in memory**, so the bot runs a **single worker**. Restarting clears it.
> 🔒 Never commit `.env`. It is already in `.gitignore`.

---

<div align="center">

**Developed by Harsh** · [github.com/HarshDevJourney](https://github.com/HarshDevJourney)

</div>