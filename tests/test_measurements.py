"""Prioritat 3: FVC, pes i IMC a cada visita, sense fer servir mai mesures posteriors."""
import numpy as np
import pandas as pd
import pytest

from ela.dynamic import dynamic_dataset
from ela.features import features_for, prepare_visits
from ela.proact import _attach_previous, build_visits, load_fvc, load_vitals
from ela.synthetic import write


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    return write(tmp_path_factory.mktemp("proact"), n=300, seed=1)


@pytest.fixture(scope="module")
def visits(data_dir):
    return prepare_visits(build_visits(data_dir, verbose=False))


def test_attach_previous_never_uses_future_and_respects_tolerance():
    visits = pd.DataFrame({"subject_id": [1, 1, 1], "days": [0.0, 30.0, 200.0]})
    meas = pd.DataFrame({"subject_id": [1, 1], "days": [10.0, 40.0], "fvc_pct": [80.0, 70.0]})
    out = _attach_previous(visits, meas, "fvc_pct", tolerance=92)
    assert np.isnan(out.loc[0, "fvc_pct"])          # l'única mesura és posterior
    assert out.loc[1, "fvc_pct"] == 80.0            # la del dia 10, no la del dia 40
    assert np.isnan(out.loc[2, "fvc_pct"])          # la darrera és de fa 160 dies > tolerància


def test_measures_are_never_after_the_visit(visits):
    for col in ("fvc_pct", "weight_kg"):
        m = visits[col].notna()
        assert m.mean() > 0.5
        assert (visits.loc[m, f"{col}_days"] <= visits.loc[m, "days"]).all()


def test_fvc_loader_best_trial_and_liters_fallback(data_dir):
    fvc = load_fvc(data_dir, verbose=False)
    assert fvc["fvc_pct"].between(5, 200).all()
    assert not fvc.duplicated(["subject_id", "days"]).any()
    raw = pd.read_csv(next(data_dir.glob("*FVC*.csv")))
    only_liters = raw["pct_of_Normal_Trial_1"].isna() & raw["Subject_Liters_Trial_1"].notna()
    assert only_liters.any()                         # el sintètic té casos sense % directe
    assert fvc["subject_id"].isin(raw.loc[only_liters, "subject_id"]).any()


def test_vitals_units_are_harmonised(data_dir):
    vit = load_vitals(data_dir, verbose=False)
    w = vit["weight_kg"].dropna()
    assert w.between(25, 250).all() and 50 < w.median() < 90   # les lliures s'han passat a kg
    assert vit["height_cm"].dropna().between(120, 220).all()


def test_derived_columns(visits):
    assert {"fvc_pct", "weight_change_pct", "bmi"} <= set(visits.columns)
    assert visits["bmi"].dropna().between(8, 60).all()
    first = visits.sort_values("days").groupby("subject_id")["weight_change_pct"].first().dropna()
    assert (first.abs() < 1e-9).mean() > 0.9         # el primer pes és la referència


def test_optional_features_reach_the_models(visits):
    for event in ("peg", "niv"):
        assert "fvc_pct" in features_for(event)
        data = dynamic_dataset(visits, event, horizon=6)
        assert {"fvc_pct", "fvc_pct_slope"} <= set(data.columns)


def test_loader_works_without_fvc_and_vitals(tmp_path):
    d = write(tmp_path / "proact", n=50, seed=2)
    for f in [*d.glob("*FVC*"), *d.glob("*VITALSIGNS*")]:
        f.unlink()
    v = build_visits(d, verbose=False)
    assert len(v) > 0 and "fvc_pct" not in v.columns
