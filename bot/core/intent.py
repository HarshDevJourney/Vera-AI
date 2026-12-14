"""Pure-regex intent classifier for inbound merchant/customer replies.

Returns an :class:`Intent` (a ``str`` enum, so it compares equal to its value):
  - AUTO_REPLY   : canned WhatsApp Business autoresponse (or an exact repeat)
  - HARD_NO      : explicit opt-out / annoyance
  - EXPLICIT_YES : strong commit ("yes", "go ahead", "haan")
  - LATER        : asks for a delay
  - OFF_TOPIC    : asks about something outside the trigger (GST, taxes, weather, ...)
  - ENGAGED      : genuine question / freeform -> handled by the LLM responder
"""
from __future__ import annotations

import re

from .constants import Intent

MAX_YES_LENGTH = 50  # longer messages containing "yes" are treated as freeform

CANNED_PATTERNS = [
    r"thank you for contacting",
    r"team will (respond|get back|revert)",
    r"automated (response|assistant|message|reply)",
    r"out of office",
    r"will (get back|respond) (to you )?(soon|shortly|asap)",
    r"office (hours|timings)",
    r"aapki jaankari ke liye.*shukriya",
    r"team tak pahuncha (denge|diya)",
    r"not currently available",
    r"away from",
    r"working hours",
]

YES_PATTERNS = [
    r"\byes\b", r"\byess+\b", r"\byep\b", r"\bsure\b",
    r"\bok(ay)?\b", r"\bgo ahead\b", r"\blet'?s do\b",
    r"\bproceed\b", r"\bconfirm(ed)?\b", r"\bdo it\b",
    r"\bsounds good\b", r"\bplease (send|share|draft|do)\b",
    r"\bhaan\b", r"\bha+n+\b", r"\bkaro\b", r"\bjaa+o?\b",
    r"\bchalega\b", r"\bbilkul\b", r"\bzaroor\b", r"\btheek hai\b",
]

HARD_NO_PATTERNS = [
    r"\bnot interested\b", r"\bdon'?t (message|contact|send|call)\b",
    r"\bstop\b", r"\bunsubscribe\b", r"\bopt.?out\b",
    r"\bremove me\b", r"\bdo not (message|contact)\b",
    r"\bband karo\b", r"\bband kar\b", r"\bmat bhejo\b", r"\bmat karo\b",
    r"\bbothering\b", r"\bspam(ming)?\b", r"\bannoying\b", r"\buseless\b",
    r"\bkoi (faayda|fayda) nahi\b",
]

LATER_PATTERNS = [
    r"\b(call|message|talk|connect|discuss)( me)? later\b",
    r"\bnext week\b", r"\bnext month\b",
    r"\bbusy (right now|today|abhi)\b",
    r"\bbaad mein\b", r"\bbaad me\b", r"\bkal\b", r"\babhi nahi\b",
    r"\bgive me (a|some )?(day|time|while)\b",
    r"\bremind me (later|tomorrow|next)\b",
]

# Off-topic keywords that don't relate to magicpin merchant growth.
OFF_TOPIC_PATTERNS = [
    r"\bgst\b", r"\bincome tax\b", r"\baccount(ing|ant)\b", r"\bca\b\s*(file|filing)",
    r"\bweather\b", r"\bcricket(?! match offer)\b",
    r"\binsurance\b", r"\brent(al)?\b",
    r"\bemployee (problem|issue)\b", r"\bsalary\b", r"\bhiring\b",
    r"\blegal (advice|notice)\b", r"\bcourt\b",
    r"\bloan\b", r"\bbank account\b",
]


def _compile(patterns: list[str]) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


_HARD_NO = _compile(HARD_NO_PATTERNS)
_CANNED = _compile(CANNED_PATTERNS)
_LATER = _compile(LATER_PATTERNS)
_OFF_TOPIC = _compile(OFF_TOPIC_PATTERNS)
_YES = _compile(YES_PATTERNS)


def classify(message: str, repeat_count: int = 0) -> tuple[Intent, str]:
    """Return ``(intent, reason)``. Order matters: most decisive checks first."""
    text = (message or "").strip().lower()
    if not text:
        return Intent.ENGAGED, "empty body"

    if _HARD_NO.search(text):
        return Intent.HARD_NO, "matched hard-no pattern"

    if _CANNED.search(text):
        return Intent.AUTO_REPLY, "matched canned auto-reply pattern"

    # The same body arriving again is an auto-reply even without a canned phrase.
    if repeat_count >= 1:
        return Intent.AUTO_REPLY, f"identical inbound body seen {repeat_count + 1} times"

    if _LATER.search(text):
        return Intent.LATER, "matched later/defer pattern"

    if _OFF_TOPIC.search(text):
        return Intent.OFF_TOPIC, "matched off-topic pattern"

    if _YES.search(text) and len(text) <= MAX_YES_LENGTH:
        return Intent.EXPLICIT_YES, "matched explicit-yes pattern (short)"

    return Intent.ENGAGED, "no decisive pattern; freeform engagement"
