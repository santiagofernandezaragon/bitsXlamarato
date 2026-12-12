"""Proves de les mètriques i de la comparació de models."""
import numpy as np
import pytest

from ela import benchmark
from ela import metrics as M
from ela.features import prepare_visits
from ela.proact import build_visits
from ela.synthetic import write


def test_metrics_perfect_and_random():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 2000)
    assert M.auc(y, y) == 1.0
    p = np.full(len(y), y.mean())
    assert abs(M.scaled_brier(y, p)) < 1e-9          # predir la prevalença = referència
    slope, citl = M.calibration_slope_intercept(y, np.clip(rng.uniform(size=len(y)), 0.01, 0.99))
    assert abs(slope) < 0.2                            # probabilitats aleatòries: pendent ~0


def test_calibration_slope_detects_overconfidence():
    rng = np.random.default_rng(1)
    lin = rng.normal(size=5000)
    y = (rng.uniform(size=5000) < 1 / (1 + np.exp(-lin))).astype(int)
    p_ok = 1 / (1 + np.exp(-lin))
    p_over = 1 / (1 + np.exp(-2 * lin))                # massa extremes
    assert abs(M.calibration_slope_intercept(y, p_ok)[0] - 1) < 0.15
    assert M.calibration_slope_intercept(y, p_over)[0] < 0.7


def test_net_benefit_reference_lines():
    y = np.array([1, 0, 0, 0])
    nb = M.net_benefit(y, np.array([0.9, 0.1, 0.1, 0.1]), thresholds=[0.2])
    assert nb.loc[0, "model"] == pytest.approx(0.25)   # 1 VP de 4, cap FP
    assert nb.loc[0, "tothom"] == pytest.approx(0.25 - 0.75 * 0.25)


def test_patient_bootstrap_resamples_patients():
    rng = np.random.default_rng(2)
    groups = np.repeat(np.arange(100), 5)
    y = np.repeat(rng.integers(0, 2, 100), 5)
    p = np.clip(y * 0.6 + rng.uniform(0, 0.4, len(y)), 0, 1)
    r = M.patient_bootstrap(y, p, groups, n=50)
    val, lo, hi = r["auc"]
    assert lo <= val <= hi


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write(tmp_path_factory.mktemp("proact"), n=500, seed=3)
    return prepare_visits(build_visits(d))


def test_benchmark_runs_and_uses_same_rows(visits, tmp_path):
    bm = benchmark.run(visits, "peg", 6, n_splits=3, n_boot=20)
    assert {"naive", "lizio", "dynamic_logistic", "dynamic_xgboost"} <= set(bm.results)
    assert "q3_swallowing" not in bm.features["lizio"]
    assert all(bm.oof[f"p_{m}"].notna().all() for m in bm.results)
    out = benchmark.save_report(bm, tmp_path)
    assert (out / "calibration_dca.png").exists() and (out / "metrics.json").exists()
    assert len(benchmark.table([bm])) == len(bm.results)


def test_missingness_shortcut_is_detected(visits):
    """Si una variable falta just als pacients que tindran la PEG, les variants ho han de delatar."""
    from ela.features import event_times
    v = visits.copy()
    will_have_peg = v["subject_id"].map(event_times(v)["peg"].notna())
    rng = np.random.default_rng(5)
    v["fvc_pct"] = np.where(will_have_peg, np.nan, rng.normal(80, 15, len(v)))
    bm = benchmark.run(v, "peg", 6, n_splits=3, n_boot=20, missingness=True)
    assert {"dynamic_xgboost_imputed", "dynamic_logistic_missing", "missing_only"} <= set(bm.results)
    assert bm.results["missing_only"]["auc"][0] > 0.65
    assert any("dades absents" in w for w in bm.warnings)
    top = bm.missing.iloc[0]
    assert top["variable"] == "fvc_pct" and top["diferència"] > 0.5


def test_no_missingness_variants_by_default(visits):
    bm = benchmark.run(visits, "peg", 6, n_splits=3, n_boot=10)
    assert "missing_only" not in bm.results and bm.missing is None
