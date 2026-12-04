"""Intervention recommendations: evidence tiers, safety constraints, human approval."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from twinie.application.service import ServiceError, TwinieService
from twinie.context.recommend import Constraints, Goal, meets, screen
from twinie_api.main import create_app
from test_context_spec import spec

CUT = 5000
DISC = dict(algorithm="fci", ci_test="fisherz_power", max_samples=CUT, enforce_setpoint_tiers=True)
GOAL = {"direction": "decrease", "min_change": 2.0}


def declared(controllable: bool = True) -> dict:
    d = spec()
    for v in d["variables"]:
        v.pop("minimum", None), v.pop("maximum", None)
        v["roles"] = [r for r in v["roles"] if r != "controllable"]
        if v["id"] == "coolant_setpoint" and controllable:
            v["roles"].append("controllable")
            v.update(minimum=10.0, maximum=35.0)
    return d


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    s = TwinieService(tmp_path_factory.mktemp("rec"))
    ds = s.load_simulator(seed=42)["dataset_id"]
    s.context.attach_specification(ds, declared())
    w = s.create_window(ds, 0, CUT, "pre_shift")["dataset_id"]
    rep = s.discover(w, DISC, acknowledge_setpoint_exogeneity=True)["report_id"]
    model = s.build_model(w, rep)["model_id"]
    ident = {q: s.identify(w, rep, model, *q)["identification_id"] for q in
             (("coolant_setpoint", "temperature"), ("temperature", "failure"))}
    return s, ds, w, ident


def ask(s, w, ident, candidates, **kw):
    return s.context.recommend(w, "coolant_setpoint", "temperature", candidates, kw.pop("goal", GOAL), kw.pop("constraints", None),
                               ident[("coolant_setpoint", "temperature")], 22.5, True, True)


def test_goal_evidence_levels_are_conservative():
    g = Goal(direction="decrease", min_change=2.0)
    assert meets(g, -3.0, -3.5, -2.5) == "conservative"
    assert meets(g, -3.0, -4.0, -1.0) == "point_only"  # interval reaches the no-change region
    assert meets(g, -1.0, -1.2, -0.8) == "no"
    assert meets(Goal(direction="increase", min_change=1.0), 2.0, 1.5, 2.5) == "conservative"


def test_screening_reasons():
    c = Constraints(allowed_direction="decrease", max_step=2.0)
    assert screen(21.0, 22.5, c, 10, 35) == []
    assert any("physical bounds" in w for w in screen(9.0, 22.5, c, 10, 35))
    assert any("exceeds the allowed maximum" in w for w in screen(30.0, 22.5, c, 10, 35))
    assert any("only 'decrease'" in w for w in screen(24.0, 22.5, c, 10, 35))
    assert any("equals the baseline" in w for w in screen(22.5, 22.5, c, 10, 35))


def test_identified_effect_selects_the_smallest_sufficient_step(world):
    s, ds, w, ident = world
    r = ask(s, w, ident, [24.0, 26.1, 30.0])
    assert (r["tier"], r["status"]) == ("IDENTIFIED", "RECOMMENDED")
    assert r["selected"]["candidate"] == 26.1  # 24.0 gives only about -1.3; 30.0 works but is a bigger step
    by = {c["candidate"]: c for c in r["candidates"]}
    assert by[24.0]["meets_goal"] == "no" and by[30.0]["meets_goal"] == "conservative"
    assert by[26.1]["evidence"]["effect"] < -2.0 and by[26.1]["evidence"]["known_caveats"] is not None
    assert r["approval"] == {"required": True, "executes_anything": False, "policy": r["approval"]["policy"]}
    assert "does not execute" in r["approval"]["policy"] and r["integrity"] == "ok"


def test_constraints_remove_candidates_before_any_effect_is_looked_at(world):
    s, ds, w, ident = world
    r = ask(s, w, ident, [26.1, 30.0, 40.0], constraints={"max_step": 5.0})
    by = {c["candidate"]: c for c in r["candidates"]}
    assert by[30.0]["rejected_because"] and "evidence" not in by[30.0]  # 7.5 > max_step
    assert any("physical bounds" in why for why in by[40.0]["rejected_because"])  # declared maximum is 35
    assert r["selected"]["candidate"] == 26.1
    only_down = ask(s, w, ident, [26.1, 30.0], constraints={"allowed_direction": "decrease"})
    assert only_down["status"] == "NO_FEASIBLE_CANDIDATE" and all(c["rejected_because"] for c in only_down["candidates"])


def test_point_estimate_alone_is_not_enough(world):
    s, ds, w, ident = world
    r = ask(s, w, ident, [26.1], goal={"direction": "decrease", "min_change": 50.0})
    assert r["status"] == "NO_FEASIBLE_CANDIDATE" and r["selected"] is None


def test_unidentified_effect_is_declined_without_running_estimates(world):
    s, ds, w, ident = world
    bad = ident[("temperature", "failure")]  # the correlation trap
    r = s.context.recommend(w, "temperature", "failure", [20.0], {"direction": "decrease", "min_change": 0.1}, None, bad)
    status = s._identifications[bad]["identification"]["status"]
    assert status != "IDENTIFIED" and r["status"] == "NOT_SUPPORTED" and r["candidates"] == [] and status in r["reasons"][0]


def test_roles_are_not_inferred_from_names(world):
    s, ds, w, ident = world
    s.context.attach_specification(ds, declared(controllable=False))  # a newer spec version drops 'controllable'
    r = ask(s, w, ident, [26.1])
    assert r["status"] == "NOT_SUPPORTED" and "not declared controllable" in r["reasons"][0]
    s.context.attach_specification(ds, declared())  # restore for the tests that follow


def test_real_data_without_identification_is_never_recommended(world):
    s, ds, w, ident = world
    r = s.context.recommend(w, "coolant_setpoint", "temperature", [26.1], GOAL)  # a window has no simulator scenario
    assert r["tier"] == "UNSUPPORTED" and r["status"] == "NOT_SUPPORTED" and "Model-based guesses are not recommended" in r["reasons"][0]


def test_lineage_and_inputs_are_checked(world):
    s, ds, w, ident = world
    with pytest.raises(ServiceError, match="another dataset or question"):
        s.context.recommend(w, "temperature", "failure", [1.0], GOAL, None, ident[("coolant_setpoint", "temperature")])
    for bad in ({"candidates": []}, {"candidates": [1.0, 1.0]}, {"candidates": [float("nan")]}, {"goal": {"direction": "up", "min_change": 1}},
                {"goal": {"direction": "decrease", "min_change": 0}}):
        args = {"candidates": [26.1], "goal": GOAL, **bad}
        with pytest.raises(ServiceError, match="Invalid recommendation request"):
            s.context.recommend(w, "coolant_setpoint", "temperature", args["candidates"], args["goal"], None, ident[("coolant_setpoint", "temperature")])


def test_simulator_tier_is_labelled_a_simulation_and_cannot_be_approved(tmp_path):
    s = TwinieService(tmp_path)
    ds = s.load_simulator(sample_count=600, seed=3)["dataset_id"]
    r = s.context.recommend(ds, "coolant_setpoint", "temperature", [28.0], {"direction": "decrease", "min_change": 1.0})
    assert (r["tier"], r["status"]) == ("SIMULATOR_ONLY", "SIMULATION_FINDING")
    assert r["candidates"][0]["evidence"]["simulation_only"] is True and "not a plant" in r["visible_limits"]["tier_meaning"]
    with pytest.raises(ServiceError, match="Only an IDENTIFIED recommendation"):
        s.context.decide_recommendation(r["recommendation_id"], "approve", "A. Rao")


def test_human_decision_is_recorded_not_executed(world):
    s, ds, w, ident = world
    r = ask(s, w, ident, [26.1])
    with pytest.raises(ServiceError, match="name the person"):
        s.context.decide_recommendation(r["recommendation_id"], "approve", "  ")
    with pytest.raises(ServiceError, match="approve"):
        s.context.decide_recommendation(r["recommendation_id"], "maybe", "A. Rao")
    a = s.context.decide_recommendation(r["recommendation_id"], "approve", "A. Rao", "reviewed limits")
    assert a["executed"] is False and a["identity_verified"] is False and a["decided_by"] == "A. Rao"
    got = s.context.get_recommendation(r["recommendation_id"])
    assert [x["decision"] for x in got["approvals"]] == ["approve"] and got["approval"]["executes_anything"] is False
    assert s.context.get_recommendation(r["recommendation_id"])["status"] == "RECOMMENDED"  # the record itself is unchanged


def test_rest_round_trip(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path))
    ds = c.post("/api/datasets/simulator", json={"sample_count": 600, "seed": 3}).json()["dataset_id"]
    body = {"treatment": "coolant_setpoint", "outcome": "temperature", "candidates": [28.0], "goal": {"direction": "decrease", "min_change": 1.0}}
    r = c.post(f"/api/datasets/{ds}/recommendations", json=body)
    assert r.status_code == 200 and r.json()["tier"] == "SIMULATOR_ONLY"
    rid = r.json()["recommendation_id"]
    assert c.get(f"/api/recommendations/{rid}").json()["approvals"] == []
    assert c.post(f"/api/recommendations/{rid}/decision", json={"decision": "approve", "decided_by": "A"}).status_code == 400
    assert c.post(f"/api/recommendations/{rid}/decision", json={"decision": "reject", "decided_by": "A. Rao"}).status_code == 200
    assert c.post(f"/api/datasets/{ds}/recommendations", json={**body, "candidates": []}).status_code == 422
    assert c.get("/api/recommendations/rec_none").status_code == 404
