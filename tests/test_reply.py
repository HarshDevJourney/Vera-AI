"""POST /v1/reply: the conversation state machine."""
from tests.conftest import NOW


def reply(client, conv_id, message, turn=2):
    r = client.post("/v1/reply", json={"conversation_id": conv_id, "from_role": "merchant",
                                       "message": message, "received_at": NOW, "turn_number": turn})
    assert r.status_code == 200, r.text
    return r.json()


AUTO = "Thank you for contacting Dr. Meera's Dental Clinic! Our team will respond shortly."


def test_unknown_conversation_waits(client):
    r = reply(client, "conv_nope", "yes")
    assert r["action"] == "wait" and r["wait_seconds"] == 3600


def test_hard_no_ends_and_stays_ended(client, conv_id):
    assert reply(client, conv_id, "Not interested. Stop messaging me.")["action"] == "end"
    assert reply(client, conv_id, "hello?")["action"] == "end"


def test_later_waits_30_minutes(client, conv_id):
    r = reply(client, conv_id, "Call me later please, busy abhi.")
    assert r == {"action": "wait", "wait_seconds": 1800, "rationale": r["rationale"]}


def test_auto_reply_probe_then_backoff_then_quarantine(client, conv_id, stores):
    first = reply(client, conv_id, AUTO)
    assert first["action"] == "send" and first["cta"] == "yes_no"
    assert "auto-reply" in first["body"] and first["body"].startswith("Meera,")

    second = reply(client, conv_id, AUTO + " ")
    assert second["action"] == "wait" and second["wait_seconds"] == 4 * 3600

    third = reply(client, conv_id, AUTO)
    assert third["action"] == "end"
    _, conversations = stores
    assert conversations.is_quarantined("m_001_drmeera_dentist_delhi")


def test_quarantined_merchant_gets_no_new_proactive_messages(client, conv_id):
    for _ in range(3):
        reply(client, conv_id, AUTO)
    r = client.post("/v1/tick", json={"now": NOW, "available_triggers": ["trg_023_competitor_opened_dentist"]})
    assert r.json()["actions"] == []


def test_identical_non_canned_message_is_treated_as_auto_reply(client, conv_id):
    reply(client, conv_id, "Hello, please leave a message.")
    r = reply(client, conv_id, "Hello, please leave a message.")
    assert r["action"] == "send" and "auto-reply" in r["body"]  # first detection -> probe


def test_explicit_yes_without_llm_sends_action_ack(client, conv_id):
    r = reply(client, conv_id, "yes please send it")
    assert r["action"] == "send" and r["cta"] == "none" and "Done" in r["body"]


def test_engaged_without_llm_waits_five_minutes(client, conv_id):
    r = reply(client, conv_id, "How would the patient draft look?")
    assert r["action"] == "wait" and r["wait_seconds"] == 300


def test_engaged_with_llm_sends_and_records_the_turn(client, conv_id, fake_llm, stores):
    fake_llm(lambda stage, p: {"body": "Sure, Dr. Meera. The trial covered 2,100 patients. Want the abstract?",
                               "cta": "yes_no", "rationale": "answer + CTA"})
    r = reply(client, conv_id, "How big was the trial?")
    assert r["action"] == "send" and r["cta"] == "yes_no"
    _, conversations = stores
    assert len(conversations.get(conv_id).turns) == 3  # opener, inbound, reply


def test_llm_with_invalid_cta_falls_back_to_the_intent_default(client, conv_id, fake_llm):
    fake_llm(lambda stage, p: {"body": "Done, sending the draft now. Anything else?", "cta": "binary"})
    assert reply(client, conv_id, "yes go ahead")["cta"] == "yes_no"


def test_off_topic_redirects_once_then_ends(client, conv_id):
    first = reply(client, conv_id, "Btw can you help me with my GST filing?")
    assert first["action"] == "send" and "outside my scope" in first["body"]
    second = reply(client, conv_id, "also what about income tax")
    assert second["action"] == "end"
