<div align="center">

# 🤖 Vera AI

**A WhatsApp merchant-assistant backend for the magicpin AI Challenge.**
Reads 4 contexts → decides *whether, what & when* to message → handles the replies.

![Python](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-106%20passing-brightgreen)

<br>

[**🌐 Live Demo**](https://vera-ai-1qqq.onrender.com/) ·
[**📖 API Docs**](https://vera-ai-1qqq.onrender.com/docs) ·
[**❤️ Health**](https://vera-ai-1qqq.onrender.com/v1/healthz) ·
[**🐙 GitHub**](https://github.com/HarshDevJourney/Vera-AI)

[Quick Start](#-quick-start-docker) · [How it works](#how-it-works) · [Screenshots](#-screenshots) · [API](#-api) · [Deploy](#deploy-on-render) · [Troubleshooting](#-troubleshooting)

</div>

---

## 👀 For Reviewers

The bot is live on Render. Click through in this order:

| # | Link | What you'll see |
|---|---|---|
| 1 | [**Live bot**](https://vera-ai-1qqq.onrender.com/) | Service info and developer name |
| 2 | [**/v1/healthz**](https://vera-ai-1qqq.onrender.com/v1/healthz) | `"status":"ok"` and whether the LLM is configured |
| 3 | [**/v1/metadata**](https://vera-ai-1qqq.onrender.com/v1/metadata) | Developer, model, approach, version |
| 4 | [**/docs**](https://vera-ai-1qqq.onrender.com/docs) | Interactive page to try every endpoint in the browser |

> ⏳ Hosted on Render's free tier. If it was idle, the **first load can take ~50 seconds** while it wakes up. Just wait and refresh.

**Want to see it work?** Open [/docs](https://vera-ai-1qqq.onrender.com/docs), then run `POST /v1/context` (load data) → `POST /v1/tick` (get messages) → `POST /v1/reply` (simulate a merchant reply). Example payloads are in the [API section](#-api). To run it yourself, start at the [Docker quick start](#-quick-start-docker).

---

## 📖 About

**Vera** is an AI assistant that talks to merchants (restaurants, salons, gyms, dentists, pharmacies) on WhatsApp for [magicpin](https://magicpin.com). For every message it looks at four things: the **category**, the **merchant**, the **trigger** (why now?) and the **customer**. It then decides whether to reach out, writes a short, fact-based message, and handles the reply, including auto-replies, "not interested" and "later". If the LLM is down or a message breaks a rule, it falls back to safe templates, so it never goes silent.

---

## ✨ Features

- 🧠 **Context-aware:** every message is built from category + merchant + trigger + customer data
- 🚦 **Smart gating:** skips expired, duplicate, over-limit, quarantined or no-consent triggers
- 🛡️ **Safety guards:** no links, no banned words, no invented prices, no repeated messages
- 🔁 **Reply handling:** detects WhatsApp auto-replies, opt-outs and "talk later"
- 🇮🇳 **Hinglish:** adds light Hindi when the merchant prefers it
- 📄 **Never silent:** template fallback if the LLM fails or is rate-limited
- 🧪 **Tested:** 106 offline tests, no API key needed
- 🐳 **Ready to ship:** Docker, docker-compose and Render configs included

## 🧰 Tech Stack

| | |
|---|---|
| **Language** | Python 3.11+ |
| **API** | FastAPI + Pydantic |
| **LLM** | Groq `gpt-oss-20b` via LiteLLM |
| **Packaging** | Docker, docker-compose |
| **Hosting** | Render |
| **Testing** | pytest, LLM-powered judge simulator |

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

<a id="how-it-works"></a>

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

## 📸 Screenshots

LLM-powered judge simulator running against the bot (`python judge_simulator.py`).

**1. Warm-up:** LLM connected, `/v1/healthz` answers in 16 ms, `/v1/metadata` reports *Team: Harsh*, and all categories and merchants load.

![Judge simulator warm-up](docs/images/judge-warmup.png)

**2. Scenarios:** auto-reply detection, intent transition (switches to action mode on *"Ok lets do it"*) and hostile handling (ends on *"Stop messaging me"*). All four scenarios pass.

![Judge simulator results](docs/images/judge-results.png)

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

**Example: ask the bot what to send**

```bash
curl -X POST http://localhost:8080/v1/tick \
  -H "Content-Type: application/json" \
  -d '{"now": "2026-04-26T10:35:00Z", "available_triggers": ["trg_004_perf_dip_bharat"]}'
```

```json
{
  "actions": [{
    "conversation_id": "conv_trg_004_perf_dip_bharat",
    "merchant_id": "m_002_bharat_dentist_mumbai",
    "send_as": "vera",
    "body": "Dr. Bharat, your calls are 50% down over the last 7 days. Want me to flag the likely cause and one fix?",
    "cta": "yes_no",
    "rationale": "Lever: specificity. Anchor: merchant.performance.delta_7d.calls."
  }]
}
```

**Example: the merchant replies "Call me later please, busy abhi."**

```bash
curl -X POST http://localhost:8080/v1/reply \
  -H "Content-Type: application/json" \
  -d '{"conversation_id": "conv_trg_004_perf_dip_bharat", "from_role": "merchant",
       "message": "Call me later please, busy abhi.",
       "received_at": "2026-04-26T10:40:00Z", "turn_number": 2}'
```

```json
{ "action": "wait", "wait_seconds": 1800, "rationale": "Merchant asked to talk later. Backing off 30 minutes." }
```

> Push the category, merchant and trigger via `/v1/context` first. Wording varies when the LLM is on; the example above is the template output.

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

<a id="deploy-on-render"></a>

## ☁️ Deploy on Render

```mermaid
flowchart LR
    G["🐙 GitHub<br/>push to main"] --> R["☁️ Render<br/>builds bot/Dockerfile"]
    K["🔑 GROQ_API_KEY<br/>set in dashboard"] --> R
    R --> U["🌐 Live URL<br/>/v1/healthz"]
```

1. Push your code: `git push origin main`
2. Render dashboard → **New +** → **Blueprint** → pick this repo → **Apply** (uses `render.yaml`)
3. Paste your `GROQ_API_KEY` when asked
4. Wait for **Live**, then open `https://<your-service>.onrender.com/v1/healthz`

<details>
<summary>Prefer a manual Web Service?</summary>

<br>

**New +** → **Web Service**, then:

| Field | Value |
|---|---|
| Language | Docker |
| Root Directory | `bot` |
| Dockerfile Path | `./Dockerfile` |
| Health Check Path | `/v1/healthz` |
| Instance Type | Free |
| Env var | `GROQ_API_KEY` = your key |

</details>

Test the live bot from your machine:

```bash
BOT_URL=https://vera-ai-1qqq.onrender.com python judge_simulator.py
```

> 😴 The free tier sleeps after ~15 min idle, so the first request can take ~50 s.
> 🔄 Every push to `main` redeploys automatically.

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
| Render: first request is very slow | Free tier was asleep. Open `/v1/healthz` and wait ~50 s |
| Render: `"configured": false` | Add `GROQ_API_KEY` under **Environment** and save |

> ⚠️ State is kept **in memory**, so the bot runs a **single worker**. Restarting clears it.
> 🔒 Never commit `.env`. It is already in `.gitignore`.

---

<div align="center">

**Developed by Harsh** · [github.com/HarshDevJourney](https://github.com/HarshDevJourney)

</div>