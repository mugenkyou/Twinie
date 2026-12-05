"""Server-side Gemini Investigation Copilot tests (mocked SDK, missing-key gate, context isolation & secret safety)."""
from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from twinie_api import copilot as copilot_mod
from twinie_api.main import create_app


@pytest.fixture
def env(tmp_path):
    app = create_app(data_dir=tmp_path)
    client = TestClient(app)
    sim = client.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 42}).json()
    client.post(
        f"/api/datasets/{sim['dataset_id']}/regime",
        json={"reference_start": 0, "reference_end": 240, "current_start": 360, "current_end": 600},
    )
    pre = client.post(f"/api/datasets/{sim['dataset_id']}/windows", json={"start": 0, "end": 240, "label": "pre"}).json()
    ask = client.post(
        "/api/investigate",
        json={"dataset_id": pre["dataset_id"], "treatment": "coolant_setpoint", "outcome": "temperature",
              "setpoints_exogenous_confirmed": True},
    ).json()
    did = ask["routing"]["decision_id"]
    client.post(f"/api/routing/decisions/{did}/accept", json={"acknowledge_setpoint_exogeneity": True})
    done = client.post(
        "/api/investigate",
        json={"dataset_id": pre["dataset_id"], "treatment": "coolant_setpoint", "outcome": "temperature",
              "routing_decision_id": did, "single_regime_confirmed": True, "temporal_continuity_confirmed": True},
    ).json()
    return dict(client=client, svc=app.state.service, sim=sim, pre=pre, done=done)


def test_copilot_requires_server_api_key_and_fails_gracefully(env, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("TWINIE_GEMINI_MODEL", "gemini-2.5-flash")

    status = env["client"].get("/api/copilot/status")
    assert status.status_code == 200
    body = status.json()
    assert body["configured"] is False
    assert body["model"] == "gemini-2.5-flash"
    assert "GEMINI_API_KEY" in body["message"]

    chat = env["client"].post("/api/copilot/chat", json={"question": "Why did cooling matter?"})
    assert chat.status_code == 503
    assert "GEMINI_API_KEY" in chat.json()["detail"]


def test_copilot_grounds_context_comparison_and_hides_secret(env, monkeypatch) -> None:
    secret = "AIzaTestSuperSecretKeyDoNotLeak"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    monkeypatch.setenv("TWINIE_GEMINI_MODEL", "gemini-2.5-pro")

    captured: dict = {}

    class _FakeModels:
        def generate_content(self, *, model, contents, config=None):
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            return SimpleNamespace(text="Coolant setpoint has an estimated negative effect on temperature.")

    class _FakeClient:
        def __init__(self, api_key: str):
            captured["api_key_received"] = api_key
            self.models = _FakeModels()

    monkeypatch.setattr(copilot_mod.genai, "Client", _FakeClient)

    # Save a second investigation on the same dataset for historical comparison grounding
    second = env["client"].post(
        "/api/investigate",
        json={
            "dataset_id": env["pre"]["dataset_id"],
            "treatment": "temperature",
            "outcome": "failure",
            "routing_decision_id": env["done"]["routing"]["decision_id"],
            "single_regime_confirmed": True,
            "temporal_continuity_confirmed": True,
        },
    ).json()

    status = env["client"].get("/api/copilot/status").json()
    assert status["configured"] is True
    assert status["model"] == "gemini-2.5-pro"

    res = env["client"].post(
        "/api/copilot/chat",
        json={
            "question": "Explain the causal result and compare it against the failure check.",
            "dataset_id": env["pre"]["dataset_id"],
            "run_id": env["done"]["run_id"],
            "investigation_id": env["done"]["investigation_id"],
            "compare_investigation_id": second["investigation_id"],
            "history": [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Ready."}],
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["model"] == "gemini-2.5-pro"
    assert "negative effect" in payload["answer"]
    assert payload["context_summary"]["has_active_run"] is True
    assert payload["context_summary"]["has_comparison"] is True
    assert secret not in json.dumps(payload)

    # Prompt inspected by the mocked SDK must contain real routing, stages, and comparison
    prompt = captured["contents"]
    assert captured["api_key_received"] == secret
    assert "fci_power_tiers" in prompt
    assert env["done"]["run_id"] in prompt
    assert "comparison" in prompt
    assert "temperature -> failure" in prompt
    assert "Hello" in prompt


def test_copilot_handles_upstream_failure_without_leaking_key_and_enforces_404(env, monkeypatch) -> None:
    secret = "AIzaLeakCheckSecretValue999"
    monkeypatch.setenv("GEMINI_API_KEY", secret)

    class _BrokenModels:
        def generate_content(self, **kwargs):
            raise RuntimeError(f"upstream rejected key {secret}")

    monkeypatch.setattr(copilot_mod.genai, "Client", lambda api_key: SimpleNamespace(models=_BrokenModels()))

    bad_ctx = env["client"].post("/api/copilot/chat", json={"question": "Hi", "dataset_id": "ds_missing"})
    assert bad_ctx.status_code == 404

    upstream_err = env["client"].post(
        "/api/copilot/chat",
        json={"question": "Explain this dataset.", "dataset_id": env["pre"]["dataset_id"]},
    )
    assert upstream_err.status_code == 502
    assert secret not in upstream_err.text


def test_copilot_falls_back_to_active_execution_and_rejects_non_finite_floats(env, monkeypatch) -> None:
    from twinie.application.execution import ExecutionRecorder

    secret = "AIzaTestFallbackKey123"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    monkeypatch.setattr(
        copilot_mod.genai,
        "Client",
        lambda api_key: SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text="Live execution summary."))),
    )

    rec = ExecutionRecorder(None, env["pre"]["dataset_id"], "coolant_setpoint", "temperature", None, workflow_version="test", registry=env["svc"].executions)
    rec.begin("dataset")
    res = env["client"].post("/api/copilot/chat", json={"question": "What stage is running?", "run_id": rec.run_id})
    assert res.status_code == 200, res.text
    assert "Live execution summary." in res.json()["answer"]

    non_finite = env["client"].post(
        "/api/discovery",
        content='{"dataset_id": "' + env["pre"]["dataset_id"] + '", "alpha": NaN}',
        headers={"Content-Type": "application/json"},
    )
    assert non_finite.status_code == 422
