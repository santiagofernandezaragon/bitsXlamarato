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


# ---------------------------------------------------------------- definicions oficials R1 i fuites
from ela.features import EVENT_FEATURES, features_for, niv_condition, peg_condition  # noqa: E402

# Característiques que contenen (directament o derivades) l'ítem que defineix la fita
_LEAKY = {
    "peg": {"q3_swallowing", "bulbar_subscore", "alsfrs_r_total", "delta_fs",
            "kings_stage_num", "mitos_stage", "gastrostomy", "q5_cutting", "fine_motor_subscore"},
    "niv": {"q12_resp_insufficiency", "respiratory_subscore", "alsfrs_r_total", "delta_fs",
            "kings_stage_num", "mitos_stage"},
}


@pytest.mark.parametrize("event", ["peg", "niv"])
def test_no_defining_items_in_features(event):
    assert not set(features_for(event)) & _LEAKY[event]


def test_official_event_definitions():
    import pandas as pd
    v = pd.DataFrame({"q3_swallowing": [4, 2, 1, 3], "gastrostomy": [False, False, False, True],
                      "q12_resp_insufficiency": [4, 3, 2, 4]})
    assert peg_condition(v).tolist() == [False, False, True, True]
    assert niv_condition(v).tolist() == [False, True, True, False]


def test_all_event_features_exist(visits):
    for event, feats in EVENT_FEATURES.items():
        missing = [f for f in feats if f not in visits.columns]
        assert not missing, (event, missing)


# ---------------------------------------------------------------- mort com a risc competitiu
def test_static_dataset_death_as_competing_risk():
    """Cas fet a mà: visites als mesos 10 i 12, horitzó de 6 mesos (finestra fins al 16)."""
    import pandas as pd
    death = {"mor_aviat": 14.0,       # dins la finestra, 2 mesos després de l'última visita
             "mor_tard": 15.5,        # dins la finestra, però 3,5 mesos després de l'última visita
             "peg_i_mor": 14.0,       # PEG al mes 12 i mort després
             "censurat": np.nan}      # sense PEG ni mort, seguiment fins al mes 12
    v = pd.DataFrame([{"subject_id": sid, "months_from_onset": t, "q3_swallowing": 3,
                       "gastrostomy": sid == "peg_i_mor" and t == 12.0, "q12_resp_insufficiency": 4,
                       "died": not np.isnan(dm), "death_months_from_onset": dm, "x": 1}
                      for sid, dm in death.items() for t in (10.0, 12.0)])

    peg = risk.build_dataset(v, "peg", 6, features=["x"]).set_index("subject_id")["target"]
    assert peg.to_dict() == {"mor_aviat": 0, "peg_i_mor": 1}

    # Si la fita és la mort, el registre la dona sempre: no s'aplica el marge de l'última visita
    dead = risk.build_dataset(v, "death", 6, features=["x"]).set_index("subject_id")["target"]
    assert dead.to_dict() == {"mor_aviat": 1, "mor_tard": 1, "peg_i_mor": 1}


# ---------------------------------------------------------------- la visita de referència no mira el futur
def test_baseline_gaps_are_not_filled_from_later_visits():
    """Si a la 1a visita falta l'FVC, ha de quedar buida: ni el model estàtic ni el Cox veuen la posterior."""
    import pandas as pd
    from ela.evaluation import landmark_dataset
    v = pd.DataFrame({"subject_id": [1, 1, 2, 2], "months_from_onset": [10.0, 20.0, 10.0, 20.0],
                      "q3_swallowing": 3, "gastrostomy": False, "q12_resp_insufficiency": 4,
                      "fvc_pct": [np.nan, 55.0, 90.0, np.nan]})
    for out in (risk.build_dataset(v, "peg", 6, features=["fvc_pct"]),
                survival_frame(v, "peg", features=["fvc_pct"])):
        fvc = out.set_index("subject_id")["fvc_pct"]
        assert np.isnan(fvc[1]) and fvc[2] == 90
    last = landmark_dataset(v, pd.Series(dtype=float), 0, ["fvc_pct"], landmark="last").set_index("subject_id")
    assert last.loc[1, "fvc_pct"] == 55 and np.isnan(last.loc[2, "fvc_pct"])
