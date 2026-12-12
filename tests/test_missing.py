"""Els valors que falten no poden fer de pista: imputació per fold, variables i recomptes."""
import runpy

import numpy as np
import pandas as pd
import pytest

from ela import competing, risk
from ela.config import ROOT
from ela.features import features_for


@pytest.mark.parametrize("make", [risk.make_models, competing._models])
def test_impute_all_gives_xgboost_the_training_median(make):
    train = pd.DataFrame({"x": [1.0, 2.0, 9.0, np.nan] * 10, "buida": np.nan, "z": range(40)})
    y = [0, 1, 1, 2] * 10 if make is competing._models else [0, 1, 1, 0] * 10
    model = make(impute_all=True)["xgboost"].fit(train, y)
    new = pd.DataFrame({"x": [np.nan, 2.0], "buida": np.nan, "z": 5.0})
    seen = model[:-1].transform(new)                         # el que rep l'XGBoost
    assert seen.notna().all().all() and list(seen.columns) == ["x", "buida", "z"]
    assert seen["x"].tolist() == [2.0, 2.0]                  # mediana de l'entrenament
    p = model.predict_proba(new)
    assert np.allclose(p[0], p[1])                           # "falta" ja no es distingeix de la mediana
    assert hasattr(make()["xgboost"], "steps")               # per defecte, imputat
    assert not hasattr(make(impute_all=False)["xgboost"], "steps")


def test_diagnostic_delay_is_only_for_death():
    for event in ("peg", "niv", "first"):
        assert "diagnostic_delay_months" not in features_for(event, dynamic=True)
    assert "diagnostic_delay_months" in features_for("death")


def test_missing_table_counts_and_hides_small_groups():
    table = runpy.run_path(str(ROOT / "scripts" / "check_missing.py"))["table"]
    cohort = pd.DataFrame({
        "gast_source": ["adverse_event"] * 20 + ["alsfrs_q5b"] * 20 + ["both"] * 2,
        "target": [1] * 10 + [0] * 10 + [1] * 5 + [0] * 15 + [1, 0],
        "fvc_pct": [np.nan] * 20 + [80.0] * 20 + [np.nan, 80.0]})
    t = table(cohort, "fvc_pct").set_index(["gast_source", "fvc_pct"])
    assert t.loc[("adverse_event", "falta")].tolist() == ["20", "100%", "50.0%"]
    assert t.loc[("alsfrs_q5b", "present")].tolist() == ["20", "100%", "25.0%"]
    assert t.loc[("both", "falta")].tolist() == ["<5", "–", "–"]
    assert t.loc[("tots", "falta"), "pacients"] == "21"


def test_q5b_label_check_detects_trials_that_fill_both_boxes():
    check = runpy.run_path(str(ROOT / "scripts" / "check_missing.py"))["q5b_label_check"]
    ids = range(20)                                          # 0-9: omplen 5a i 5b; 10-19: gastrostomia real
    fake = np.array([i < 10 for i in ids])
    cohort = pd.DataFrame({"subject_id": ids, "target": 1, "gast_source": "alsfrs_q5b",
                           "diagnostic_delay_months": np.where(fake, np.nan, 8.0)})
    subjects = pd.DataFrame({"gast_time": np.where(fake, 0, 90)}, index=ids)
    visits = pd.DataFrame({"subject_id": ids, "days": np.where(fake, 0, 90),
                           "q5_cutting": np.where(fake, 4, np.nan), "q3_swallowing": np.where(fake, 4, 1)})
    t = check(cohort, visits, subjects).set_index("retard diagnòstic")
    assert t.loc["falta"].tolist() == ["10", "100%", "100%", "100%"]
    assert t.loc["present"].tolist() == ["10", "0%", "0%", "0%"]
    assert t.loc["tots", "5a també omplert"] == "50%"
