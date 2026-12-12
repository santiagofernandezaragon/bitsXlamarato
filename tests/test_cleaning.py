"""Proves del muntatge de les dades netejades (src/cleaning), amb taules fetes a mà i sintètiques."""
import numpy as np
import pandas as pd
import pytest

from cleaning.build import _attach_previous, build_visits_long, write_all
from cleaning.outcome import all_subject_ids, build_outcome, gastrostomy_events
from cleaning.validate import validate
from ela.synthetic import cleaning_tables


def outcome_of(t):
    return build_outcome(t["ALSFRS"], gastrostomy_events(t["ADVERSEEVENTS"]), t["ALSHISTORY"], t["DEATHDATA"],
                         [t["ALSFRS"], t["FVC"], t["SVC"], t["VITALSIGNS"]], all_subject_ids(t))


def test_outcome_covers_patients_missing_from_deathdata():
    t = cleaning_tables(n=200, seed=3)
    out = outcome_of(t).set_index("subject_id")
    missing = set(t["DEMOGRAPHICS"]["subject_id"]) - set(t["DEATHDATA"]["subject_id"])
    with_q5b = set(t["ALSFRS"].loc[t["ALSFRS"]["q5b"].notna(), "subject_id"])
    assert missing & with_q5b                                   # el cas que abans es perdia
    assert set(out.index) == set(t["DEMOGRAPHICS"]["subject_id"])
    assert out.loc[sorted(missing & with_q5b), "gast_event"].eq(1).all()
    assert out["gast_event"].notna().all()
    assert not out.loc[sorted(missing), "died"].any()


def test_patient_without_any_followup_is_not_administratively_censored():
    t = cleaning_tables(n=20, seed=3)
    t["DEMOGRAPHICS"] = pd.concat([t["DEMOGRAPHICS"], pd.DataFrame({"subject_id": [999]})], ignore_index=True)
    r = outcome_of(t).set_index("subject_id").loc[999]
    assert r["censor_reason"] == "no_followup" and np.isnan(r["censor_time"])


def test_attach_previous_never_uses_the_future():
    grid = pd.DataFrame({"subject_id": [1] * 4, "delta_days": [0, 30, 60, 200]})
    src = pd.DataFrame({"subject_id": [1, 1, 1], "delta_days": [10, 40, 55], "x": [80.0, 70.0, np.nan]})
    v = _attach_previous(grid, src, "x", tolerance=92, keep_day=True)
    # dia 0: només n'hi ha de posteriors; dia 60: la del 55 és buida; dia 200: massa antiga
    assert v["x"].fillna(-1).tolist() == [-1, 80, 70, -1]
    assert v["x_days"].fillna(-1).tolist() == [-1, 10, 40, -1]


def test_questionnaire_is_only_attached_on_its_own_day():
    t = cleaning_tables(n=100, seed=3)
    visits, _ = build_visits_long(t, t["ALSHISTORY"])
    key = ["subject_id", "delta_days"]
    rows = visits.loc[visits["q1"].notna(), key]
    assert len(rows) == len(t["ALSFRS"]) < len(visits)
    assert len(rows.merge(t["ALSFRS"][key], on=key)) == len(rows)
    has_fvc = visits["fvc_pct"].notna()
    assert has_fvc.any() and (visits["fvc_pct_days"] <= visits["delta_days"])[has_fvc].all()


def test_write_all_and_validate(tmp_path, monkeypatch):
    t = cleaning_tables(n=60, seed=3)
    t["LABS"] = t["LABS"].assign(delta_months=0.0, unit_std="g/L")
    t["VITALSIGNS"] = t["VITALSIGNS"].assign(weight_kg=t["VITALSIGNS"]["weight_kg"].clip(30, 250))
    t["FVC"] = t["FVC"].assign(fvc_pct=t["FVC"]["fvc_pct"].clip(1, 120))
    t.update(NEUROFILAMENT=pd.DataFrame(), MUSCLESTRENGTH=pd.DataFrame({"a": []}), HANDGRIPSTRENGTH=pd.DataFrame({"a": []}))
    monkeypatch.setattr("cleaning.validate.EXPECTED_EVENTS", (1, 60))
    monkeypatch.setattr("cleaning.validate.EXPECTED_PREVALENT", (0, 60))
    data = write_all(tmp_path, t)
    assert validate(data)["events"] > 0
    assert not [c for c in data["features"] if "_days_" in c]   # el dia de la mesura no és una mesura
    assert data["features"]["q1_last"].notna().mean() > 0.9

    data["visits"].loc[data["visits"]["fvc_pct_days"].first_valid_index(), "fvc_pct_days"] = 10_000
    with pytest.raises(SystemExit, match="posteriors"):
        validate(data)
