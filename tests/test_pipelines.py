"""Proves de cap a cap sobre dades sintètiques (format PRO-ACT)."""
import numpy as np
import pytest

from ela import risk, survival
from ela.features import event_times, prepare_visits, survival_frame
from ela.proact import build_visits
from ela.synthetic import write


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write(tmp_path_factory.mktemp("proact"), n=400, seed=0)
    return prepare_visits(build_visits(d))


def test_loader_drops_old_alsfrs_and_builds_time(visits):
    assert visits["is_alsfrs_r"].all()
    assert visits["months_from_onset"].gt(0).all()
    assert {"kings_stage", "mitos_stage", "delta_fs", "bulbar_onset"} <= set(visits.columns)


def test_event_times_consistent(visits):
    ev = event_times(visits)
    # Una fita observada no pot ser posterior a l'última visita (PEG/VNI es detecten a visites)
    for e in ("peg", "niv"):
        obs = ev[e].dropna()
        assert (obs <= ev.loc[obs.index, "last_visit"]).all()


def test_survival_frame_excludes_baseline_events(visits):
    sf = survival_frame(visits, "peg")
    assert (sf["duration"] > 0).all()
    ev = event_times(visits)
    t0 = visits.groupby("subject_id")["months_from_onset"].min()
    had_at_start = ev["peg"].notna() & (ev["peg"] <= t0)
    assert not set(had_at_start[had_at_start].index) & set(sf["subject_id"])


@pytest.mark.parametrize("event", ["peg", "death"])
def test_risk_pipeline_runs_and_beats_chance(visits, event):
    res = risk.run(visits, event, horizon=12, n_splits=3)
    assert res.oof[[f"p_{m}" for m in res.metrics]].notna().all().all()
    for m in res.metrics.values():
        assert m["auc_lo"] <= m["auc"] <= m["auc_hi"]
        assert m["auc"] > 0.6


def test_survival_pipeline(visits):
    res = survival.run(visits, "death", n_splits=3)
    assert 0.5 < res.c_index_cv <= 1
    assert np.isfinite(res.summary["HR"]).all()
