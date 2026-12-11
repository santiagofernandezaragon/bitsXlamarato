import numpy as np
import pandas as pd
import pytest

from ela.alsfrs import ITEMS, add_scores, delta_fs
from ela.evaluation import landmark_dataset
from ela.staging import add_stages, first_time_reaching, kings_stage, mitos_stage


def patient(**overrides):
    row = {c: 4 for c in ITEMS}
    row["gastrostomy"] = False
    row.update(overrides)
    return row


def df(*rows):
    return pd.DataFrame(list(rows))


# ---------------------------------------------------------------- ALSFRS-R
def test_total_and_subscores():
    d = add_scores(df(patient(), patient(q1_speech=2, q8_walking=1)))
    assert d["alsfrs_r_total"].tolist() == [48, 43]
    assert d["bulbar_subscore"].tolist() == [12, 10]
    assert d["gross_motor_subscore"].tolist() == [12, 9]


def test_total_nan_if_item_missing():
    d = add_scores(df(patient(q3_swallowing=np.nan)))
    assert np.isnan(d["alsfrs_r_total"].iloc[0])


def test_delta_fs():
    assert delta_fs(36, 12) == pytest.approx(1.0)
    assert np.isnan(delta_fs(36, 0))


# ---------------------------------------------------------------- MiToS
@pytest.mark.parametrize("overrides, expected", [
    ({}, 0),
    ({"q8_walking": 1}, 1),                              # moviment
    ({"q6_dressing": 0}, 1),                             # moviment (via ítem 6)
    ({"q8_walking": 1, "q6_dressing": 1}, 1),            # mateix domini, compta 1
    ({"q3_swallowing": 1}, 1),                           # deglució
    ({"q1_speech": 1}, 0),                               # comunicació requereix 1 I 4
    ({"q1_speech": 1, "q4_handwriting": 0}, 1),          # comunicació
    ({"q10_dyspnea": 1}, 1),                             # respiració
    ({"q12_resp_insufficiency": 3}, 0),                  # VNI intermitent no basta
    ({"q12_resp_insufficiency": 2}, 1),                  # VNI nocturna contínua
    ({"q8_walking": 0, "q3_swallowing": 0, "q1_speech": 0,
      "q4_handwriting": 0, "q12_resp_insufficiency": 0}, 4),
])
def test_mitos(overrides, expected):
    assert mitos_stage(df(patient(**overrides))).iloc[0] == expected


def test_mitos_death_and_missing():
    d = df(patient(), patient(q3_swallowing=np.nan))
    s = mitos_stage(d, dead=pd.Series([True, False]))
    assert s.iloc[0] == 5
    assert pd.isna(s.iloc[1])


def test_mitos_known_even_with_missing_when_or_is_true():
    # moviment perdut per l'ítem 8 encara que falti el 6
    d = df(patient(q8_walking=0, q6_dressing=np.nan))
    assert mitos_stage(d).iloc[0] == 1


# ---------------------------------------------------------------- King's
@pytest.mark.parametrize("overrides, label", [
    ({}, "0"),
    ({"q2_salivation": 3}, "1"),
    ({"q1_speech": 3, "q4_handwriting": 3}, "2"),
    ({"q3_swallowing": 3, "q5_cutting": 2, "q8_walking": 3}, "3"),
    ({"q1_speech": 3, "gastrostomy": True}, "4A"),
    ({"q12_resp_insufficiency": 3}, "4B"),
    ({"q10_dyspnea": 0}, "4B"),
    ({"q10_dyspnea": 1}, "0"),                           # dispnea 1 no és 4B
    ({"gastrostomy": True, "q12_resp_insufficiency": 2}, "4B"),  # 4B té prioritat
])
def test_kings(overrides, label):
    assert kings_stage(df(patient(**overrides)))["kings_stage"].iloc[0] == label


def test_kings_numeric_and_death():
    d = df(patient(gastrostomy=True), patient())
    k = kings_stage(d, dead=pd.Series([False, True]))
    assert k["kings_stage_num"].tolist() == [4.0, 5.0]
    assert k["kings_stage"].tolist() == ["4A", "5"]


def test_add_stages_columns():
    out = add_stages(df(patient()))
    for c in ["mitos_stage", "kings_stage", "kings_bulbar", "mitos_breathing"]:
        assert c in out


# ---------------------------------------------------------------- targets
def visits_fixture():
    return pd.DataFrame({
        "subject_id": ["A", "A", "A", "B", "B", "C"],
        "months_from_onset": [10, 14, 20, 5, 30, 8],
        "gastrostomy": [False, True, True, False, False, False],
        "x": [1, 2, 3, 4, 5, 6],
    })


def test_first_time_reaching():
    v = visits_fixture()
    r = first_time_reaching(v, v["gastrostomy"]).set_index("subject_id")
    assert r.loc["A"].tolist() == [14, 1]
    assert r.loc["B"].tolist() == [30, 0]


def test_landmark_dataset_excludes_censored_and_prior_events():
    v = visits_fixture()
    ev = pd.Series({"A": 14.0, "B": np.nan, "C": np.nan})
    out = landmark_dataset(v, ev, horizon_months=6, feature_cols=["x"]).set_index("subject_id")
    assert out.loc["A", "target"] == 1      # PEG als 14 < 10+6
    assert out.loc["B", "target"] == 0      # seguit fins al mes 30, sense PEG
    assert "C" not in out.index             # només una visita -> desconegut
