#!/usr/bin/env python3
"""End-to-end smoke test against a RUNNING bot (``uvicorn bot.app:app --port 8080``).

    python scripts/smoke_api.py tick              # compose messages for several triggers
    python scripts/smoke_api.py reply             # walk the /v1/reply state machine
    python scripts/smoke_api.py tick --base-url https://your-app.onrender.com
"""
from __future__ import annotations

import argparse
import json

from _common import DEFAULT_BASE_URL, NOW, Api, load_seed_dataset

TICK_TRIGGERS = [
    "trg_001_research_digest_dentists",
    "trg_004_perf_dip_bharat",
    "trg_010_ipl_match_delhi",
    "trg_018_supply_atorvastatin_recall",
    "trg_007_bridal_followup_kavya",
]
REPLY_TRIGGER = "trg_001_research_digest_dentists"
REPLY_CASES = [
    ("auto_reply (1st)", "Thank you for contacting Dr. Meera's Dental Clinic! Our team will respond shortly."),
    ("auto_reply (2nd)", "Thank you for contacting Dr. Meera's Dental Clinic! Our team will respond shortly."),
    ("later", "Call me later please, busy abhi."),
    ("explicit yes", "yes please send it"),
    ("engaged", "How big was the trial?"),
    ("hard no", "Not interested. Stop messaging me."),
]


def run_tick(api: Api, triggers: list[str]) -> None:
    status, body = api.post("/v1/tick", {"now": NOW, "available_triggers": triggers})
    print(f"/v1/tick -> HTTP {status}, {len(body.get('actions', []))} action(s)\n")
    for action in body.get("actions", []):
        print(f"- {action['trigger_id']}  ->  {action['merchant_id']}  [{action['send_as']}, cta={action['cta']}]")
        print(f"    {action['body']}\n    rationale: {action['rationale']}\n")


def run_reply(api: Api) -> None:
    status, body = api.post("/v1/tick", {"now": NOW, "available_triggers": [REPLY_TRIGGER]})
    if not body.get("actions"):
        raise SystemExit("tick produced no action (already sent? POST /v1/teardown and retry)")
    conv_id = body["actions"][0]["conversation_id"]
    print(f"conversation: {conv_id}\n")
    for turn, (label, message) in enumerate(REPLY_CASES, start=2):
        status, reply = api.post("/v1/reply", {"conversation_id": conv_id, "from_role": "merchant",
                                               "message": message, "received_at": NOW, "turn_number": turn})
        print(f"[{label}] {message!r}\n  -> HTTP {status} {json.dumps(reply, ensure_ascii=False)}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", choices=["tick", "reply"])
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--keep-state", action="store_true", help="don't POST /v1/teardown first")
    args = parser.parse_args()

    api = Api(args.base_url)
    status, health = api.get("/v1/healthz")
    print(f"healthz -> {status} (llm configured: {health.get('llm', {}).get('configured')})\n")

    if not args.keep_state:
        api.post("/v1/teardown", {})
    api.push_dataset(load_seed_dataset())

    run_tick(api, TICK_TRIGGERS) if args.scenario == "tick" else run_reply(api)


if __name__ == "__main__":
    main()
