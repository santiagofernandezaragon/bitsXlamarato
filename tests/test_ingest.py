import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_demo_hospital import make

from ela.alsfrs import ITEMS
from ela.competing import dynamic_first_dataset
from ela.features import event_times, features_for, prepare_visits
from ela.ingest import _norm, _synonym, load_hospital


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make(tmp_path_factory.mktemp("hospital"), n=80, seed=3)


def small(**cols) -> pd.DataFrame:
    """Dos pacients i tres visites, sense cap afectació."""
    df = pd.DataFrame({"pacient": ["A", "A", "B"], "data_visita": ["2024-01-10", "2024-05-10", "2024-02-01"],
                       "data_inici": ["2023-01-10", "", "2023-06-01"], **{f"q{i}": 4 for i in range(1, 13)}})
    return df.assign(**cols)


def load(df: pd.DataFrame, tmp_path, mapping=None, **kw) -> pd.DataFrame:
    df.to_csv(tmp_path / "h.csv", index=False, **kw)
    return load_hospital(tmp_path / "h.csv", mapping)


def by_id(v: pd.DataFrame) -> pd.DataFrame:
    return event_times(prepare_visits(v.assign(subject_id=v["subject_id"].astype(str)))).sort_index()


def test_both_formats_give_the_same_result(demo):
    csv, xlsx, _ = demo
    pd.testing.assert_frame_equal(load_hospital(csv), load_hospital(xlsx))


def test_contract_a_columns_and_values_match_source(demo):
    csv, _, src = demo
    v = load_hospital(csv)
    src = src.sort_values(["subject_id", "days"]).assign(subject_id=lambda d: d["subject_id"].astype(str))
    m = v.assign(_d=(v["months_from_onset"] * 100).round()).merge(
        src.assign(_d=(src["months_from_onset"] * 100).round()), on=["subject_id", "_d"], suffixes=("", "_src"))
    assert len(m) == len(v) == len(src)
    for c in [*ITEMS, "age", "alsfrs_r_total", "death_months_from_onset"]:
        np.testing.assert_allclose(m[c], m[f"{c}_src"], equal_nan=True)
    assert (m["sex"] == m["sex_src"]).all() and (m["site_of_onset"] == m["site_of_onset_src"]).all()
    # L'FVC del fitxer es respecta quan n'hi ha
    has = m["fvc_pct_src"].notna()
    np.testing.assert_allclose(m.loc[has, "fvc_pct"], m.loc[has, "fvc_pct_src"])
    p = prepare_visits(v)
    assert set(features_for("first", dynamic=True)) <= set(p.columns)


def test_labels_match_synthetic(demo):
    csv, xlsx, src = demo
    src = src.drop(columns=[c for c in src if c.endswith("_date") or c in ("peg_days", "niv_days")])
    expected = by_id(src)
    for path in (csv, xlsx):
        pd.testing.assert_frame_equal(by_id(load_hospital(path)), expected, check_index_type=False)
    prep = lambda v: dynamic_first_dataset(prepare_visits(v.assign(subject_id=v["subject_id"].astype(str))), 6)
    a, b = prep(load_hospital(csv)), prep(src)
    assert {1, 2} <= set(a["target"])
    assert a["target"].tolist() == b["target"].tolist()


def test_peg_and_niv_labels_come_from_the_dates_alone(demo, tmp_path):
    """Amb els ítems 3 i 12 sempre normals, només les dates de PEG i VNI poden donar les etiquetes."""
    csv, _, src = demo
    df = pd.read_csv(csv, sep=";", decimal=",", encoding="latin-1", dtype=str)
    df["Deglución"] = df["Insuficiencia respiratoria"] = "4"
    df.to_csv(tmp_path / "h.csv", sep=";", index=False)
    got, expected = by_id(load_hospital(tmp_path / "h.csv")), by_id(src)
    assert expected["peg"].notna().any() and expected["niv"].notna().any()
    pd.testing.assert_frame_equal(got[["peg", "niv"]], expected[["peg", "niv"]], check_index_type=False)


def test_peg_after_last_visit_uses_the_grace_period(tmp_path):
    v = load(small(data_peg=["", "2024-06-10", "2025-06-01"]), tmp_path)
    ev = by_id(v)
    assert ev.loc["A", "peg"] == pytest.approx(517 / 30.44)      # un mes després de l'última visita: compta
    assert np.isnan(ev.loc["B", "peg"])                          # més d'un any després: no ho sabem


@pytest.mark.parametrize("ext", ["yaml", "json"])
def test_mapping_has_priority(tmp_path, ext):
    df = small(pes=[70, 69, 80], pes_balanca=[60, 59, 50])
    assert load(df, tmp_path)["weight_kg"].tolist() == [70, 69, 80]
    m = tmp_path / f"map.{ext}"
    m.write_text("pes_balanca: weight_kg\n" if ext == "yaml" else '{"Pes balança": "pes"}', encoding="utf-8")
    assert load(df, tmp_path, m)["weight_kg"].tolist() == [60, 59, 50]


def test_mapping_rejects_unknown_variables(tmp_path):
    with pytest.raises(ValueError, match="no és cap variable estàndard"):
        load(small(), tmp_path, {"pacient": "inventada"})


def test_missing_id_is_a_clear_error(tmp_path):
    with pytest.raises(ValueError) as e:
        load(small().drop(columns="pacient"), tmp_path)
    assert "subject_id" in str(e.value) and "data_visita" in str(e.value) and "mapping" in str(e.value)


def test_never_prints_values(tmp_path, capsys):
    df = small(pacient=["NHC777", "NHC777", "NHC888"], pes=["63,7", "no_mesurat", "81,3"], sexe=["X9", "X9", "H"])
    load(df, tmp_path, sep=";")
    out = capsys.readouterr().out
    assert "1 valors" in out                                     # avisa del que no entén...
    for secret in ("NHC777", "63,7", "63.7", "no_mesurat", "X9", "2024-01-10"):
        assert secret not in out                                 # ...sense dir què hi havia
    # Sense capçalera, els "noms" de columna són dades d'un pacient: l'error no els ensenya
    (tmp_path / "x.csv").write_text("NHC777,63.7\nNHC888,81.3\n")
    with pytest.raises(ValueError) as e:
        load_hospital(tmp_path / "x.csv")
    assert "NHC777" not in str(e.value)


@pytest.mark.parametrize("sep,enc", [(",", "utf-8"), (";", "latin-1"), ("\t", "utf-8-sig")])
def test_separators_encodings_and_decimal_comma(tmp_path, sep, enc):
    df = small(**{"Alçada": ["1,60", "1,60", "1,75"], "pes": ["70,5", "69,1", "80"]})
    v = load(df, tmp_path, sep=sep, encoding=enc)
    assert v["weight_kg"].tolist() == [70.5, 69.1, 80]
    assert v["bmi"].iloc[0] == pytest.approx(70.5 / 1.6 ** 2)


def test_relative_days_give_the_same_as_dates(tmp_path):
    a = load(small(data_peg=["", "2024-05-01", ""]), tmp_path)
    b = load(small(data_visita=[0, 121, 0], data_inici=[-365, -365, -245], data_peg=["", 112, ""]), tmp_path)
    pd.testing.assert_frame_equal(a, b)
    with pytest.raises(ValueError, match="mateix format"):
        load(small(data_inici=[-365, -365, -245]), tmp_path)


@pytest.mark.parametrize("values,expected", [(["H", "H", "M"], ["Male", "Male", "Female"]),
                                             (["M", "M", "F"], ["Male", "Male", "Female"]),
                                             (["dona", "dona", "Hombre"], ["Female", "Female", "Male"]),
                                             (["M", "M", "M"], [None] * 3)])     # només 'M': ambigu
def test_sex_codes(tmp_path, values, expected):
    got = load(small(sexe=values), tmp_path)["sex"]
    assert [None if pd.isna(x) else x for x in got] == expected


def test_wide_with_plain_numeric_suffixes(tmp_path):
    """q1_2 és l'ítem 1 de la visita 2; alsfrs_12 tot sol és l'ítem 12."""
    df = pd.DataFrame({"id": ["A", "B"], "fecha_inicio": ["2023-01-10", "2023-06-01"],
                       **{f"fecha_visita_{k}": [d, e] for k, d, e in [(1, "2024-01-10", "2024-02-01"), (2, "2024-05-10", "")]},
                       **{f"q{i}_{k}": [5 - k, 4 if k == 1 else ""] for k in (1, 2) for i in range(1, 13)}})
    v = load(df, tmp_path)
    assert v["subject_id"].tolist() == ["A", "A", "B"] and v["alsfrs_r_total"].tolist() == [48, 36, 48]


@pytest.mark.parametrize("name,var", [
    ("ALSFRS_12", "q12_resp_insufficiency"), ("Ítem 5", "q5_cutting"), ("item03", "q3_swallowing"),
    ("Q1_Speech", "q1_speech"), ("R_2_Orthopnea", "q11_orthopnea"), ("Deglución", "q3_swallowing"),
    ("FECHA_VISITA", "visit_date"), ("Data d'inici", "onset_date"), ("CVF %", "fvc_pct"), ("Peso (kg)", "weight_kg"),
    ("Lloc d’inici", "site_of_onset"), ("Fecha éxitus", "death_date")])
def test_synonyms(name, var):
    assert _synonym(_norm(name))[0] == var


@pytest.mark.parametrize("name", ["Q10_Respiratory", "ALSFRS total", "item13", "metge"])
def test_not_confused_with_an_item(name):
    assert _synonym(_norm(name)) is None
