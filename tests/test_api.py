"""Proves de l'API de predicció (Contracte B)."""
import numpy as np
import pytest

from ela import api, competing
from ela.features import prepare_visits
from ela.proact import build_visits
from ela.synthetic import write


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write(tmp_path_factory.mktemp("proact"), n=500, seed=2)
    return prepare_visits(build_visits(d))


@pytest.fixture(scope="module")
def model_path(visits, tmp_path_factory):
    res = competing.run_dynamic(visits, horizon=12, n_splits=3)
    import joblib
    p = tmp_path_factory.mktemp("models") / "competing_12m.joblib"
    joblib.dump({"models": res.models, "classes": res.classes, "features": res.features,
                 "horizon": res.horizon, "metrics": res.metrics}, p)
    return p


def _one_patient(visits):
    sid = visits.groupby("subject_id").size().idxmax()
    return visits[visits["subject_id"] == sid]


def test_contract_columns_and_probabilities(visits, model_path):
    out = api.predict_patient(_one_patient(visits), model_path=model_path)
    assert list(out.columns) == api.COLUMNS
    s = out[["p_peg", "p_niv", "p_death", "p_none"]].sum(axis=1)
    assert np.allclose(s, 1, atol=1e-6)
    assert out["p_niv_before_peg"].between(0, 1).all()
    assert set(out["window"]) <= set(api.WINDOW_LABELS)
    assert not out["is_stub"].any()
    assert out["months_from_onset"].is_monotonic_increasing
    assert all(len(f) == 3 for f in out["top_features"])


def test_stub_when_no_model(visits, monkeypatch):
    monkeypatch.setattr(api, "find_model", lambda *a, **k: None)
    with pytest.warns(UserWarning):
        out = api.predict_patient(_one_patient(visits))
    assert out["is_stub"].all() and list(out.columns) == api.COLUMNS


def test_rejects_several_patients(visits, model_path):
    with pytest.raises(ValueError):
        api.predict_patient(visits, model_path=model_path)


def test_window_rules():
    assert api.window(0.2, 0.05, 0.05) == "oberta"
    assert api.window(0.7, 0.1, 0.05) == "oberta"       # VNI abans però amb risc baix: no és alarma
    assert api.window(0.2, 0.1, 0.35) == "tancant-se"   # risc de PEG alt
    assert api.window(0.7, 0.4, 0.1) == "risc elevat"
    assert api.window(0.1, 0.0, 0.0, fvc_pct=45) == "risc elevat"


def test_window_thresholds_relative_to_population_risk():
    base = {"peg": 0.076, "niv": 0.11}          # risc mitjà a 6 mesos (PRO-ACT)
    # 0,20 de PEG no passa el llindar absolut antic (0,30) però és > 2x el risc mitjà
    assert api.window(0.3, 0.05, 0.20) == "oberta"
    assert api.window(0.3, 0.05, 0.20, base_risk=base) == "tancant-se"
    # VNI 0,25 (> 2 x 0,11) i arribaria abans que la PEG -> risc elevat
    assert api.window(0.7, 0.25, 0.05, base_risk=base) == "risc elevat"
    # risc per sota de 2x la mitjana i la PEG arribaria abans -> oberta
    assert api.window(0.3, 0.15, 0.10, base_risk=base) == "oberta"


def test_niv_before_peg_alone_is_not_an_alarm():
    base = {"peg": 0.11, "niv": 0.21}
    assert api.window(0.9, 0.30, 0.03, base_risk=base) == "oberta"       # VNI primer però risc < 2x
    assert api.window(0.9, 0.45, 0.03, base_risk=base) == "risc elevat"  # VNI primer i risc >= 2x
    assert api.window(0.2, 0.10, 0.25, base_risk=base) == "tancant-se"   # PEG >= 2x
