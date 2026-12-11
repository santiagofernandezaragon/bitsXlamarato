"""Proves de la predicció dinàmica (prioritat 1) i dels riscos competitius (prioritat 2)."""
import numpy as np
import pandas as pd
import pytest

from ela import competing, dynamic
from ela.features import (GRACE_MONTHS, add_history, event_times, features_for,
                          prepare_visits)
from ela.proact import build_visits
from ela.synthetic import write


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write(tmp_path_factory.mktemp("proact"), n=500, seed=1)
    return prepare_visits(build_visits(d))


# ---------------------------------------------------------------- sense informació del futur
def test_history_uses_only_past(visits):
    sid = visits.groupby("subject_id").size().idxmax()
    v1 = visits[visits["subject_id"] == sid].copy()
    v2 = v1.copy()
    v2.loc[v2.index[-1], "alsfrs_wo_peg"] -= 10          # canviem NOMÉS l'última visita
    h1, h2 = add_history(v1), add_history(v2)
    cols = [c for c in h1.columns if c.endswith(("_slope", "_recent"))]
    pd.testing.assert_frame_equal(h1[cols].iloc[:-1], h2[cols].iloc[:-1])
    assert h1["alsfrs_wo_peg_slope"].iloc[0] != h1["alsfrs_wo_peg_slope"].iloc[0]  # NaN a la 1a visita


@pytest.mark.parametrize("event", ["peg", "niv", "first"])
def test_dynamic_features_have_no_defining_items(event):
    feats = set(features_for(event, dynamic=True))
    if event in ("peg", "first"):
        assert not {f for f in feats if "q3" in f or f.startswith(("bulbar_subscore", "alsfrs_r_total",
                                                                    "delta_fs_slope", "mitos", "kings"))}
    if event in ("niv", "first"):
        assert not {f for f in feats if "q12" in f or f.startswith(("respiratory_subscore", "alsfrs_r_total"))}


# ---------------------------------------------------------------- dataset dinàmic
def test_dynamic_dataset_labels(visits):
    H = 6
    d = dynamic.dynamic_dataset(visits, "peg", H)
    ev = event_times(visits)
    te = d["subject_id"].map(ev["peg"])
    assert not (te.notna() & (te <= d["_t"])).any()                     # fita ja passada: fora
    pos = d["target"] == 1
    assert ((te[pos] > d.loc[pos, "_t"]) & (te[pos] <= d.loc[pos, "_t"] + H)).all()
    # Pes per pacient: cada pacient suma 1
    assert np.allclose(d.groupby("subject_id")["weight"].sum(), 1)


def test_death_in_window_is_known_negative():
    v = pd.DataFrame({
        "subject_id": [1, 1], "months_from_onset": [10.0, 12.0],
        "q3_swallowing": [3, 3], "gastrostomy": [False, False], "q12_resp_insufficiency": [4, 4],
        "died": [True, True], "death_months_from_onset": [12.0 + GRACE_MONTHS - 1] * 2, "x": [1, 2],
    })
    d = dynamic.dynamic_dataset(v, "peg", 6, features=["x"])
    assert len(d) == 2 and (d["target"] == 0).all()                    # mort sense PEG -> 0 conegut
    v["death_months_from_onset"] = 12.0 + GRACE_MONTHS + 1                # massa després de l'última visita
    d = dynamic.dynamic_dataset(v, "peg", 6, features=["x"])
    assert len(d) == 0                                                   # podria haver tingut PEG: desconegut


def test_dynamic_run(visits):
    res = dynamic.run(visits, "peg", 6, n_splits=3)
    assert res.metrics["logistic"]["auc"] > 0.6
    assert {"visita", "n"} <= set(res.metrics_by_visit.columns)


# ---------------------------------------------------------------- riscos competitius
def test_first_event_frame(visits):
    fe = competing.first_event_frame(visits)
    assert set(fe["code"]) <= {0, 1, 2, 3, 4}
    assert (fe["duration"] > 0).all()
    curves, table = competing.cumulative_incidence(fe)
    for cif in curves.values():
        assert cif.is_monotonic_increasing and cif.max() <= 1
    # La suma de CIF no pot superar 1
    assert table.filter(like="CIF 24m").sum().iloc[0] <= 1 + 1e-9


def test_dynamic_first_excludes_rows_after_peg_or_niv(visits):
    d = competing.dynamic_first_dataset(visits, 12)
    ev = event_times(visits)
    t_any = d["subject_id"].map(ev[["peg", "niv"]].min(axis=1))
    assert not (t_any.notna() & (t_any <= d["_t"])).any()


def test_competing_run(visits):
    res = competing.run_dynamic(visits, 12, n_splits=3)
    for m in res.metrics.values():
        assert 0.5 < m["auc_macro_ovr"] <= 1
    probs = res.oof.filter(like="p_logistic_")
    assert np.allclose(probs.sum(axis=1), 1)
