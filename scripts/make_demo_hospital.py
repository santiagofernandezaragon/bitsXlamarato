"""Dos fitxers d'un hospital FICTICI, amb els mateixos pacients, per provar `ela.ingest`.

Ús:
    python scripts/make_demo_hospital.py [--n 150] [--seed 7]

Surten de `synthetic.py` (cap valor clínic) i es desen a data/demo_hospital/ (fora del git):
    hospital_llarg_es.csv : una fila per visita, castellà, separador ';', decimals amb coma, latin-1
    hospital_ample_ca.xlsx: una fila per pacient, català, columnes amb sufix _v1, _v2...
"""
import argparse
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from ela.alsfrs import ITEMS
from ela.config import DATA
from ela.features import niv_condition, peg_condition
from ela.proact import build_visits
from ela.synthetic import write

OUT = DATA / "demo_hospital"
ES_ITEMS = ["Habla", "Salivación", "Deglución", "Escritura", "Cortar comida", "Vestirse", "Girarse en la cama",
            "Caminar", "Subir escaleras", "Disnea", "Ortopnea", "Insuficiencia respiratoria"]


def demo_visits(n: int, seed: int) -> pd.DataFrame:
    """Visites sintètiques amb dates de calendari i la data de la primera PEG i VNI observades."""
    with tempfile.TemporaryDirectory() as tmp:
        v = build_visits(write(tmp, n, seed), verbose=False)
    ids = v["subject_id"]
    rng = np.random.default_rng(seed)
    start = pd.Series(pd.Timestamp("2021-01-01") + pd.to_timedelta(rng.integers(0, 900, ids.max() + 1), unit="D"))
    day = lambda d: ids.map(start) + pd.to_timedelta(d, unit="D")
    v["peg_days"] = v["days"].where(peg_condition(v)).groupby(ids).transform("min")
    v["niv_days"] = v["days"].where(niv_condition(v)).groupby(ids).transform("min")
    v["death_days"] = v["death_days"].where(v["died"].eq(True))
    for c in ("days", "onset_days", "diagnosis_days", "peg_days", "niv_days", "death_days"):
        v[c.replace("_days", "_date") if c != "days" else "visit_date"] = day(v[c])
    v["bulbar"] = v["site_of_onset"].str.contains("Bulbar")
    v[["fvc_pct", "weight_kg"]] = v[["fvc_pct", "weight_kg"]].round(1)
    v["height_cm"] = (np.sqrt(v["weight_kg"] / v["bmi"]) * 100).groupby(ids).transform("first").round()
    return v.sort_values(["subject_id", "days"]).reset_index(drop=True)


def long_es(v: pd.DataFrame) -> pd.DataFrame:
    f = lambda c: v[c].dt.strftime("%d/%m/%Y")
    out = pd.DataFrame({"NHC": v["subject_id"], "Fecha visita": f("visit_date"), "Sexo": v["sex"].map({"Male": "H", "Female": "M"}),
                        "Edad": v["age"], "Altura (cm)": v["height_cm"], "Fecha inicio": f("onset_date"),
                        "Fecha diagnóstico": f("diagnosis_date"),
                        "Forma inicio": v["bulbar"].map({True: "Bulbar", False: "Espinal"})})
    for name, c in zip(ES_ITEMS, ITEMS):
        out[name] = v[c].astype("Int64")
    return out.assign(**{"CVF (%)": v["fvc_pct"], "Peso (kg)": v["weight_kg"], "Fecha PEG": f("peg_date"),
                         "Fecha VNI": f("niv_date"), "Fecha éxitus": f("death_date"), "Médico": "ficticio"})


def wide_ca(v: pd.DataFrame) -> pd.DataFrame:
    g = v.groupby("subject_id")
    out = pd.DataFrame({"Sexe": g["sex"].first().map({"Male": "Home", "Female": "Dona"}), "Edat": g["age"].first(),
                        "Alçada": g["height_cm"].first() / 100, "Data inici símptomes": g["onset_date"].first(),
                        "Data de diagnòstic": g["diagnosis_date"].first(),
                        "Lloc d'inici": g["bulbar"].first().map({True: "bulbar", False: "espinal"}),
                        "Data PEG": g["peg_date"].first(), "Data VNI": g["niv_date"].first(),
                        "Data defunció": g["death_date"].first()})
    k = g.cumcount() + 1
    per_visit = {"visit_date": "Data visita", **{c: f"ALSFRS_{i}" for i, c in enumerate(ITEMS, 1)},
                 "fvc_pct": "Capacitat vital", "weight_kg": "Pes"}
    for i in range(1, k.max() + 1):
        block = v[k == i].set_index("subject_id")[list(per_visit)]
        out = out.join(block.rename(columns={c: f"{name}_v{i}" for c, name in per_visit.items()}))
    return out.rename_axis("Pacient").reset_index()


def make(out_dir: Path = OUT, n: int = 150, seed: int = 7) -> tuple[Path, Path, pd.DataFrame]:
    """Escriu els dos fitxers. Retorna (csv, xlsx, visites sintètiques d'origen)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    v = demo_visits(n, seed)
    csv, xlsx = out_dir / "hospital_llarg_es.csv", out_dir / "hospital_ample_ca.xlsx"
    long_es(v).to_csv(csv, sep=";", decimal=",", index=False, encoding="latin-1")
    wide_ca(v).to_excel(xlsx, index=False)
    return csv, xlsx, v


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=150, help="pacients")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    csv, xlsx, v = make(OUT, a.n, a.seed)
    print(f"Hospital FICTICI: {v['subject_id'].nunique()} pacients, {len(v)} visites\n  {csv}\n  {xlsx}")
