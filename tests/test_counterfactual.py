import asyncio

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from twinie.engine.causal_model.counterfactual import fit_counterfactual
from twinie.engine.evidence import EvidenceClass
from twinie.integrations.mcp.server import TwinieServer
from twinie_api.main import create_app


def scenario(seed=9, form="hinge", n=600):
    rng = np.random.default_rng(seed)
    z = rng.uniform(-1, 1, n)
    x = np.clip(rng.uniform(-1, 1, n) + 0.35 * z, -1.2, 1.2)
    x[0], z[0] = -0.35, 0.0
    target = 0.65

    def response(treatment):
        if form == "hinge":
            return 1.2 * treatment + 8 * np.maximum(treatment, 0)
        if form == "quadratic":
            return 8 * treatment**2
        if form == "linear":
            return 3.0 * treatment
        return np.zeros_like(treatment)

    y = response(x) + rng.normal(0, 0.2, n)
    if form != "null":
        y += 2 * z
    estimate = {
        "treatment": "x", "outcome": "y", "adjustment_set": ["z"], "baseline_value": x[0],
        "target_value": target, "status": "ESTIMATED", "outcome_type": "continuous", "ci_lower": 0.1, "ci_upper": 7.0,
    }
    return pd.DataFrame({"x": x, "z": z, "y": y}), estimate, y[0] + response(target) - response(x[0])


@pytest.mark.parametrize("form,expected,tolerance", [("linear", "additive_linear", 0.08),
                                                      ("hinge", "additive_hinges", 0.35),
                                                      ("quadratic", "additive_quadratic", 0.08)])
def test_held_out_selection_and_known_confounded_scenario(form, expected, tolerance):
    data, estimate, truth = scenario(form=form)
    result = fit_counterfactual(data, estimate, 0, assumptions_confirmed=True, implied_null=False, identification_status="IDENTIFIED")
    assert result["evidence_class"] == EvidenceClass.MODEL_BASED_COUNTERFACTUAL
    assert result["functional_form"] == expected
    assert result["predicted_outcome"] == pytest.approx(truth, abs=tolerance)
    assert result["reference_outcome"] == data.iloc[0].y
    assert result["diagnostics"]["training_rows"] + result["diagnostics"]["holdout_rows"] == len(data) - 1


def test_reference_outcome_does_not_enter_selection_fit_or_bootstrap():
    data, estimate, _ = scenario(form="quadratic")
    settings = dict(assumptions_confirmed=True, implied_null=False, identification_status="IDENTIFIED")
    first = fit_counterfactual(data, estimate, 0, **settings)
    data.loc[0, "y"] += 1000
    second = fit_counterfactual(data, estimate, 0, **settings)
    assert first["diagnostics"] == second["diagnostics"]
    assert first["functional_form"] == second["functional_form"]
    assert second["predicted_outcome"] == pytest.approx(first["predicted_outcome"] + 1000)
    assert second["outcome_interval"] == pytest.approx([x + 1000 for x in first["outcome_interval"]])


@pytest.mark.parametrize("case,reason", [
    ("confirmation", "additive and invariant"), ("unidentified", "Formal identification did not pass"), ("implied_null", "pathway"),
    ("missing", "Missing values"), ("small", "Too few"), ("outside", "training domain"),
    ("null", "held-out RMSE"), ("baseline", "must equal"),
    ("negative_row", "outside the registered dataset"), ("past_last_row", "outside the registered dataset"),
    ("binary", "continuous outcomes only"), ("rank_deficient", "stable fit"),
    ("no_contrast", "distinct finite"), ("no_interval", "bootstrap interval"),
    ("unsupported_contrast", "Treatment value outside observed support."),
])
def test_fail_closed(case, reason):
    data, estimate, _ = scenario(form="null" if case == "null" else "hinge", n=50 if case == "small" else 600)
    reference_row = {"negative_row": -1, "past_last_row": len(data)}.get(case, 0)
    if case == "outside":
        estimate["target_value"] = 2.0
    if case == "missing":
        data.loc[1, "z"] = np.nan
    if case == "baseline":
        estimate["baseline_value"] = -0.5
    if case == "binary":
        estimate["outcome_type"] = "binary"
    if case == "rank_deficient":
        data["duplicate_adjustment"] = data.z
        estimate["adjustment_set"].append("duplicate_adjustment")
    if case == "no_contrast":
        estimate["target_value"] = estimate["baseline_value"]
    if case == "no_interval":
        estimate["ci_lower"] = None
    if case == "unsupported_contrast":
        estimate.update(status="UNSUPPORTED", reasoning=["Treatment value outside observed support."])
    result = fit_counterfactual(data, estimate, reference_row, assumptions_confirmed=case != "confirmation",
                                implied_null=case == "implied_null",
                                identification_status="UNSUPPORTED" if case == "unidentified" else "IDENTIFIED")
    assert result["evidence_class"] == EvidenceClass.UNSUPPORTED_EFFECT
    assert reason in result["abstention_reason"]
    assert "predicted_outcome" not in result and "outcome_interval" not in result


def test_rest_mcp_and_reloaded_record_keep_evidence(tmp_path):
    data, estimate, _ = scenario()
    app = create_app(tmp_path)
    service = app.state.service
    dataset_id = service.load_csv_bytes("scenario.csv", data.to_csv(index=False).encode(), 100_000, generic=True)["dataset_id"]
    # Seed the registered contrast to exercise the adapters independently of graph discovery.
    service._estimates["est_test"] = {"estimate": estimate, "dataset_id": dataset_id,
                                      "report_id": "r_test", "model_id": "m_test", "identification_id": "i_test"}
    service._identifications["i_test"] = {"identification": {"status": "IDENTIFIED", "implied_null_effect": False, "assumptions": []}}
    with TestClient(app) as client:
        endpoint = "/api/counterfactuals"
        invalid = client.post(endpoint, json={"estimate_id": "est_test", "reference_row": 0, "evidence_class": "OBSERVATIONALLY_IDENTIFIED"})
        assert invalid.status_code == 422
        payload = {"estimate_id": "est_test", "reference_row": 0, "assumptions_confirmed": True}
        response = client.post(endpoint, json=payload)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["evidence_class"] == "MODEL_BASED_COUNTERFACTUAL"
        assert result["estimand"] == "observed_row_counterfactual_outcome"
        assert result["reference_row"] == 0 and result["target_value"] == 0.65 and result["adjustment_set"] == ["z"]
        assert result["fitting_data"]["source"] == "csv_upload" and result["fitting_data"]["row_count"] == len(data)
        assert result["dataset_fingerprint"] and result["diagnostics"]["holdout_rmse"]["quadratic"] is not None
        assert "additive disturbance" in " ".join(result["assumptions"]) and "invariant" in " ".join(result["assumptions"])
        assert "model-selection" in " ".join(result["limitations"]) and "conditional" in result["uncertainty_interpretation"]
        assert client.get(f'{endpoint}/{result["counterfactual_id"]}').json() == result
        rest_abstention = client.post(endpoint, json={**payload, "assumptions_confirmed": False}).json()
        assert rest_abstention["evidence_class"] == "UNSUPPORTED_EFFECT" and "predicted_outcome" not in rest_abstention
        bad_row = client.post(endpoint, json={**payload, "reference_row": -1}).json()
        assert bad_row["evidence_class"] == "UNSUPPORTED_EFFECT" and "outside" in bad_row["abstention_reason"]
        assert "outcome_interval" not in bad_row
        legacy = {key: value for key, value in result.items() if key not in {
            "estimand", "fitting_data", "limitations", "uncertainty_interpretation", "integrity_sha256", "integrity", "record_version",
        }}
        legacy.update(counterfactual_id="cf_legacy", model_version="additive-outcome-v1")
        saved_legacy = service.counterfactuals.add(legacy)
        assert client.get(f"{endpoint}/cf_legacy").json() == saved_legacy
    mcp = TwinieServer(tmp_path)
    _, reloaded = asyncio.run(mcp.call_tool("get_counterfactual", {"counterfactual_id": result["counterfactual_id"]}))
    assert reloaded == result
    mcp._service = service
    _, mcp_abstention = asyncio.run(mcp.call_tool("fit_counterfactual", {**payload, "reference_row": -1}))
    for key in ("evidence_class", "abstention_reason", "limitations", "fitting_data", "estimand"):
        assert mcp_abstention[key] == bad_row[key]
    assert "predicted_outcome" not in mcp_abstention
