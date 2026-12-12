"""Carregador de les dades netejades (subjects.csv + visits_long.csv). Tot sintètic o fet a mà."""
import numpy as np
import pandas as pd
import pytest

from ela import competing, dynamic, risk
from ela.alsfrs import ITEMS
from ela.features import GRACE_MONTHS, event_times, features_for, prepare_visits
from ela.proact import build_visits, build_visits_processed
from ela.synthetic import write, write_processed

Q = ["q1", "q2", "q3", "q4", "q5a", "q6", "q7", "q8", "q9", "r_1", "r_2", "r_3"]

# Columnes que surten del carregador i que prepare_visits fa servir
LOADER_COLUMNS = ["subject_id", "days", "months_from_onset", *ITEMS, "gastrostomy", "alsfrs_r_total",
                  "bulbar_subscore", "fine_motor_subscore", "gross_motor_subscore", "respiratory_subscore",
                  "age", "sex", "site_of_onset", "onset_days", "diagnosis_days", "fvc_pct", "fvc_pct_days",
                  "weight_kg", "weight_kg_days", "weight_change_pct", "bmi"]


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write_processed(tmp_path_factory.mktemp("net"), n=500, seed=1)
    return prepare_visits(build_visits_processed(d, verbose=False, raw_dirs=()))


def make(tmp_path, rows, **subject):
    """Un pacient (id 1) amb inici de símptomes al dia -304,4 (10 mesos abans del dia 0)."""
    cols = ["subject_id", "delta_days", "time_since_onset", *Q, "q10", "fvc_pct", "weight_kg", "height_cm", "bmi"]
    v = pd.DataFrame([{"subject_id": 1, "time_since_onset": r["delta_days"] + 304.4, **r} for r in rows])
    v.reindex(columns=[*cols, *v.columns.difference(cols)]).to_csv(tmp_path / "visits_long.csv", index=False)
    s = {"subject_id": 1, "age": 60, "sex": "F", "site_of_onset": "Bulbar", "onset_delta": -304.4,
         "diagnosis_delta": -100, "died": False, "death_days": np.nan, "gast_time": np.nan, "gast_event": 0}
    pd.DataFrame([{**s, **subject}]).to_csv(tmp_path / "subjects.csv", index=False)
    return build_visits_processed(tmp_path, verbose=False)


def full(day, **changes):
    return {"delta_days": day, **dict.fromkeys(Q, 3), **changes}


def test_mapping_units_and_recomputed_scores(tmp_path):
    items = dict(zip(Q, [4, 3, 2, 1, 0, 4, 3, 2, 1, 0, 4, 3]))
    v = make(tmp_path, [{"delta_days": 30.44, **items, "fvc_pct": 80}], died=True, death_days=304.4)
    r = v.iloc[0]
    assert r[ITEMS].tolist() == list(items.values())             # mateix ordre: r_1 -> q10_dyspnea...
    assert r["months_from_onset"] == pytest.approx(11) and r["days"] == 30.44
    assert r["death_months_from_onset"] == pytest.approx(20) and r["died"]
    assert (r["alsfrs_r_total"], r["bulbar_subscore"], r["respiratory_subscore"]) == (27, 9, 7)
    assert (r["onset_days"], r["diagnosis_days"], r["fvc_pct_days"]) == (-304.4, -100, 30.44)


def test_keeps_only_alsfrs_r_rows(tmp_path):
    """Fora: ALSFRS antiga i dies només amb constants. Un ítem perdut no elimina la visita."""
    old = full(30, q10=3, r_1=np.nan, r_2=np.nan, r_3=np.nan)    # ALSFRS antiga
    v = make(tmp_path, [full(0), old, {"delta_days": 60, "weight_kg": 70}, full(90, q2=np.nan)])
    assert v["days"].tolist() == [0, 90] and np.isnan(v["alsfrs_r_total"].iloc[1])


def test_visits_after_gastrostomy_are_kept_without_item_5(tmp_path):
    v = make(tmp_path, [full(0), full(100, q5a=np.nan), full(200)], gast_time=90, gast_event=1)
    assert v["days"].tolist() == [0, 100, 200]
    assert v["gastrostomy"].tolist() == [False, True, True]
    assert event_times(v).loc[1, "peg"] == pytest.approx((100 + 304.4) / 30.44)


def test_gastrostomy_date_comes_from_original_alsfrs(tmp_path):
    """Amb l'ALSFRS original mana el 5b sense 5a; els punters de Git LFS no compten com a original."""
    make(tmp_path, [full(0), full(90), full(180, q5a=np.nan)], gast_time=90, gast_event=1)   # 90 = 5b fals
    raw = tmp_path / "datasets"
    raw.mkdir()
    f = raw / "F_PROACT_ALSFRS.csv"
    f.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 7130190\n")
    v = build_visits_processed(tmp_path, verbose=False, raw_dirs=(raw,))
    assert v["gastrostomy"].tolist() == [False, True, True]      # punter: es fa servir gast_time
    pd.DataFrame({"subject_id": 1, "ALSFRS_Delta": [0, 90, 180],
                  "Q5a_Cutting_without_Gastrostomy": [3, 3, np.nan],
                  "Q5b_Cutting_with_Gastrostomy": [np.nan, 3, 2]}).to_csv(f, index=False)
    v = build_visits_processed(tmp_path, verbose=False, raw_dirs=(raw,))
    assert v["gastrostomy"].tolist() == [False, False, True]


def test_old_export_carries_measures_forward_with_their_day(tmp_path):
    v = make(tmp_path, [full(0, fvc_pct=80), full(60), full(200)])
    assert v["fvc_pct"].fillna(-1).tolist() == [80, 80, -1]      # com a molt 92 dies
    assert v["fvc_pct_days"].fillna(-1).tolist() == [0, 0, -1]


def test_adverse_event_gastrostomy_counts_even_with_item_5a(tmp_path):
    v = make(tmp_path, [full(0), full(100)], gast_time=90, gast_event=1)
    assert v["gastrostomy"].tolist() == [False, True]


@pytest.mark.parametrize("months_after, counted", [(GRACE_MONTHS - 1, True), (GRACE_MONTHS + 1, False)])
def test_gastrostomy_after_last_visit(tmp_path, months_after, counted):
    """Cap visita la mostra: compta amb el mateix marge que la mort (GRACE_MONTHS)."""
    v = make(tmp_path, [full(0), full(30.44)], gast_time=30.44 * (1 + months_after), gast_event=1)
    assert not v["gastrostomy"].any()
    peg = event_times(v).loc[1, "peg"]
    assert peg == pytest.approx(11 + months_after) if counted else np.isnan(peg)


def test_real_measurement_day_is_used_when_available(tmp_path, capsys):
    v = make(tmp_path, [full(30, fvc_pct=80, fvc_pct_days=12, weight_kg=70, weight_kg_days=30)])
    assert v.loc[0, ["fvc_pct_days", "weight_kg_days"]].tolist() == [12, 30]
    assert "versió antiga" not in capsys.readouterr().out
    make(tmp_path, [full(30, fvc_pct=80)])                      # sense el dia real: dades antigues
    assert "versió antiga" in capsys.readouterr().out


def test_warns_when_gastrostomies_are_false(tmp_path, capsys):
    make(tmp_path, [full(0), full(90)], gast_time=90, gast_event=1, gast_source="alsfrs_q5b")
    assert "GASTROSTOMIES FALSES" in capsys.readouterr().out
    make(tmp_path, [full(0), full(90, q5a=np.nan)], gast_time=90, gast_event=1, gast_source="alsfrs_q5b")
    assert "GASTROSTOMIES FALSES" not in capsys.readouterr().out


def test_weight_reference_comes_from_any_row(tmp_path):
    rows = [{"delta_days": -10, "weight_kg": 80, "height_cm": 200}, full(0, weight_kg=76), full(30)]
    v = make(tmp_path, rows)
    assert v["weight_change_pct"].iloc[0] == pytest.approx(-5)   # el primer pes és d'un dia sense ALSFRS-R
    assert v["bmi"].iloc[0] == pytest.approx(19)
    assert v["weight_kg_days"].tolist() == [0, 0]                # el pes s'arrossega, amb el seu dia


def test_same_contract_as_raw_loader(visits, tmp_path):
    raw = prepare_visits(build_visits(write(tmp_path, n=100, seed=1), verbose=False))
    assert set(raw.columns) <= set(visits.columns)
    assert "albumin" not in visits                               # cap analit de laboratori
    assert visits["sex_male"].notna().all() and visits["bulbar_onset"].nunique() == 2


def test_pipelines_run_on_processed_data(visits):
    assert risk.run(visits, "peg", 12, n_splits=3).metrics["logistic"]["auc"] > 0.6
    assert dynamic.run(visits, "peg", 6, n_splits=3).metrics["logistic"]["auc"] > 0.6
    assert competing.run_dynamic(visits, 12, n_splits=3).metrics


# ---------------------------------------------------------------- fuites per l'ítem 5
@pytest.mark.parametrize("event", ["peg", "first"])
def test_item_5_cannot_reach_peg_features(visits, event):
    """q5 és buit precisament quan hi ha gastrostomia: cap predictor de la PEG en pot dependre.

    No mirem només els noms: esborrem q5 de totes les visites i cap característica
    (totals, ΔFS, pendents i canvis recents inclosos) no pot canviar.
    """
    assert visits["q5_cutting"].isna().any()
    feats = [c for c in features_for(event, dynamic=True) if c in visits.columns]
    assert not {"q5_cutting", "fine_motor_subscore"} & set(feats)

    base = visits[LOADER_COLUMNS]
    without = base.assign(q5_cutting=np.nan, alsfrs_r_total=np.nan, fine_motor_subscore=np.nan)
    pd.testing.assert_frame_equal(prepare_visits(base)[feats], prepare_visits(without)[feats])
