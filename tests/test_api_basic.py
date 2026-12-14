"""Health, metadata, root and context endpoints (plus developer attribution)."""


def test_root_reports_developer(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["developer"] == "Harsh"


def test_metadata_matches_contract_and_names_harsh(client):
    r = client.get("/v1/metadata")
    assert r.status_code == 200
    body = r.json()
    assert {"team_name", "team_members", "model", "approach", "contact_email",
            "version", "submitted_at"} <= body.keys()
    assert body["team_name"] == "Harsh"
    assert body["team_members"] == ["Harsh"]


def test_healthz_never_leaks_key_details(client):
    r = client.get("/v1/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["contexts_loaded"]) == {"category", "merchant", "customer", "trigger"}
    assert "configured" in body["llm"]
    assert "key_len" not in str(body) and "gsk_" not in str(body)


def test_context_push_accepts_then_rejects_stale_version(client, push):
    first = push("merchant", "m_x", {"merchant_id": "m_x"}, version=1)
    assert first.status_code == 200 and first.json()["accepted"] is True
    assert first.json()["ack_id"] == "ack_m_x_v1"

    stale = push("merchant", "m_x", {"merchant_id": "m_x"}, version=1)
    assert stale.status_code == 409
    assert stale.json() == {"accepted": False, "reason": "stale_version", "current_version": 1}

    assert push("merchant", "m_x", {"merchant_id": "m_x"}, version=2).status_code == 200


def test_context_push_validates_scope_and_version(client):
    bad_scope = client.post("/v1/context", json={"scope": "nope", "context_id": "x", "version": 1, "payload": {}})
    bad_version = client.post("/v1/context", json={"scope": "merchant", "context_id": "x", "version": 0, "payload": {}})
    assert bad_scope.status_code == 422 and bad_version.status_code == 422


def test_healthz_reflects_loaded_contexts(client, loaded):
    counts = client.get("/v1/healthz").json()["contexts_loaded"]
    assert counts == {"category": 5, "merchant": 10, "customer": 15, "trigger": 25}


def test_teardown_clears_everything(client, loaded):
    assert client.post("/v1/teardown").json() == {"ok": True}
    assert sum(client.get("/v1/healthz").json()["contexts_loaded"].values()) == 0


def test_debug_endpoints_are_disabled_by_default(client):
    assert client.get("/v1/debug/state").status_code == 404
