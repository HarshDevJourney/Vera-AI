#!/usr/bin/env python3
"""Run the Reasoner -> Writer -> Guards pipeline directly (needs a real LLM API key).

    GROQ_API_KEY=... python scripts/smoke_llm.py
    GROQ_API_KEY=... python scripts/smoke_llm.py trg_010_ipl_match_delhi
"""
from __future__ import annotations

import asyncio
import sys

from _common import load_seed_dataset

from bot.config import settings
from bot.core.composer import compose
from bot.core.context import ContextBundle, category_slug_for, with_id

DEFAULT_TRIGGERS = [
    "trg_001_research_digest_dentists",
    "trg_004_perf_dip_bharat",
    "trg_010_ipl_match_delhi",
    "trg_018_supply_atorvastatin_recall",
    "trg_007_bridal_followup_kavya",
]


async def main(trigger_ids: list[str]) -> None:
    if not settings.llm_configured:
        raise SystemExit("Set GROQ_API_KEY (or GEMINI_API_KEY) first.")
    data = load_seed_dataset()
    for trigger_id in trigger_ids:
        trigger = with_id(data["trigger"][trigger_id], trigger_id)
        merchant = data["merchant"][trigger["merchant_id"]]
        category = data["category"][category_slug_for(trigger, merchant)]
        customer = data["customer"].get(trigger.get("customer_id") or "")
        print(f"\n===== {trigger_id} ({trigger.get('kind')}) -> {trigger['merchant_id']} =====")
        msg = await compose(ContextBundle(category, merchant, trigger, customer))
        if not msg:
            print("  DROPPED (nothing shippable)")
            continue
        brief = msg.get("_brief", {})
        print(f"  signal : {brief.get('best_signal')}\n  lever  : {brief.get('lever')} | "
              f"cta={msg.get('cta')} | send_as={brief.get('send_as')}")
        print(f"\n  {msg.get('body')}\n\n  rationale: {msg.get('rationale')}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or DEFAULT_TRIGGERS))
