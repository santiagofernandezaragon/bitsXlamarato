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


def test_contributions_explain_log_odds(visits, model_path):
    """Les contribucions sumen exactament log(P(towards)/P(against)) del model, menys els interceptes.

    Així el signe que mostra l'app és el correcte (+ puja el risc de `towards`). Amb el model real
    l'app fa servir towards=1 (PEG primer), against=0 (cap); el sintètic no té la classe 'cap'.
    """
    import joblib
    bundle = joblib.load(model_path)
    pipe, classes, feats = bundle["models"]["logistic"], bundle["classes"], bundle["features"]
    X = _one_patient(visits).reindex(columns=feats).astype(float)
    a, b = (1, 0) if 0 in classes else (classes[0], classes[1])
    contrib = api._contributions(pipe, classes, feats, X, towards=a, against=b, k=None)
    lr = pipe.steps[-1][1]
    P = pipe.predict_proba(X)
    i1, i0 = classes.index(a), classes.index(b)
    expected = np.log(P[:, i1] / P[:, i0]) - (lr.intercept_[i1] - lr.intercept_[i0])
    got = np.array([sum(d["contribution"] for d in row) for row in contrib])
    assert np.allclose(got, expected, atol=1e-6)
    assert all(d["imputed"] == bool(np.isnan(X.iloc[r][d["feature"]]))
               for r, row in enumerate(contrib) for d in row)


def test_contract_has_peg_contributions(visits, model_path):
    out = api.predict_patient(_one_patient(visits), model_path=model_path)
    assert "peg_contribs" in out
    for d in out["feature_contribs"].iloc[-1]:          # VNI vs PEG: el sintètic té les dues
        assert {"feature", "value", "contribution", "imputed"} <= set(d)


def test_peg_contributions_are_effects_on_peg_probability(visits, model_path):
    """Cada contribució és P(PEG primer) menys la que tindria amb aquella variable a la mediana."""
    import joblib
    bundle = joblib.load(model_path)
    pipe, classes, feats = bundle["models"]["logistic"], bundle["classes"], bundle["features"]
    X = _one_patient(visits).reindex(columns=feats).astype(float)
    X.iloc[-1, 0] = np.nan                                   # una variable sense dada
    contrib = api._peg_contributions(pipe, classes, feats, X, k=None)
    med = pipe.steps[0][1].statistics_
    X_imp = X.fillna(dict(zip(feats, med)))
    base = api._p_peg(pipe, classes, X_imp)
    r = len(X) - 1
    for d in contrib[r]:
        j = feats.index(d["feature"])
        alt = X_imp.iloc[[r]].copy()
        alt.iloc[0, j] = med[j]
        assert np.isclose(d["contribution"], base[r] - api._p_peg(pipe, classes, alt)[0], atol=1e-9)
        if d["imputed"]:
            assert d["contribution"] == 0
    assert any(d["imputed"] for d in contrib[r])
