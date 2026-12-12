"""Carregador de PRO-ACT ja netejat pel pipeline de `src/cleaning` (subjects.csv + visits_long.csv).

`build_visits_processed(dir)` retorna la mateixa taula que `proact.build_visits` (Contracte A).
Només es llegeixen les columnes de COLMAP_*: ni el laboratori ni features_subject.csv
(que resumeix tot el seguiment i, per tant, té fuita del futur).

ÍTEM 5: visits_long.csv no porta el 5b, així que `q5a` és buit a les visites fetes amb
gastrostomia. Exigir els 12 ítems sense excepció esborraria justament les visites on es
detecta la PEG. Regla: calen els 12 ítems, i `q5a` només pot faltar si ja hi ha gastrostomia
(days >= gast_time). En aquestes files q5_cutting, la subescala motora fina i el total són NaN.

VERSIONS: les dades generades abans de corregir `src/cleaning` (sense `fvc_pct_days` ni
`weight_kg_days`) també es llegeixen, però amb un avís: unien cada font amb la visita més propera
a ±15 dies, també posterior, i només calculaven el desenllaç dels pacients de DEATHDATA.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .alsfrs import ITEMS, add_scores
from .features import GRACE_MONTHS
from .proact import DAYS_PER_MONTH

COLMAP_VISITS = {
    "subject_id": "subject_id",
    "delta_days": "days",
    "time_since_onset": "days_from_onset",
    "q1": "q1_speech",
    "q2": "q2_salivation",
    "q3": "q3_swallowing",
    "q4": "q4_handwriting",
    "q5a": "q5_cutting",
    "q6": "q6_dressing",
    "q7": "q7_turning",
    "q8": "q8_walking",
    "q9": "q9_stairs",
    # "q10" és l'ítem respiratori de l'ALSFRS antiga, NO la dispnea: no es llegeix
    "r_1": "q10_dyspnea",
    "r_2": "q11_orthopnea",
    "r_3": "q12_resp_insufficiency",
    "fvc_pct": "fvc_pct",            # ja substitueix l'FVC per la SVC quan falta
    "weight_kg": "weight_kg",
    "height_cm": "height_cm",
    "bmi": "bmi",
}

COLMAP_SUBJECTS = {
    "subject_id": "subject_id",
    "age": "age",
    "sex": "sex",
    "site_of_onset": "site_of_onset",
    "onset_delta": "onset_days",
    "diagnosis_delta": "diagnosis_days",
    "died": "died",
    "death_days": "death_days",
    "gast_time": "gast_time",
    "gast_event": "gast_event",
}

# Dia real de la mesura. Només a les dades generades amb el `src/cleaning` corregit.
MEASURE_DAYS = ("fvc_pct_days", "weight_kg_days")

_TEXT = {"subject_id", "sex", "site_of_onset", "died", "gast_source"}
_REPEAT_DAYS = 15      # finestra d'unió de la versió antiga del pipeline d'origen


def _read(path: Path, colmap: dict[str, str], optional: tuple = ()) -> pd.DataFrame:
    header = pd.read_csv(path, nrows=0).columns
    colmap = {**colmap, **{c: c for c in optional if c in header}}
    missing = sorted(set(colmap) - set(header))
    if missing:
        raise KeyError(f"{path.name}: falten les columnes {missing}")
    df = pd.read_csv(path, usecols=list(colmap), low_memory=False).rename(columns=colmap)
    for c in df.columns.difference(list(_TEXT)):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _add_weight(v: pd.DataFrame) -> pd.DataFrame:
    """weight_change_pct respecte al primer pes registrat, i bmi. Cal cridar-la amb TOTES les files."""
    v = v.sort_values(["subject_id", "days"])
    g = v.groupby("subject_id")
    first_w = g["weight_kg"].transform("first")                 # primer valor no nul
    v["weight_change_pct"] = (v["weight_kg"] - first_w) / first_w * 100
    # L'alçada sol constar només a la visita basal: on falta el bmi, el calculem amb la primera alçada
    v["bmi"] = v["bmi"].fillna(v["weight_kg"] / (g["height_cm"].transform("first") / 100) ** 2)
    for c in ("fvc_pct", "weight_kg"):
        if f"{c}_days" not in v:
            v[f"{c}_days"] = v["days"].where(v[c].notna())
    return v


def build_visits_processed(base: Path, verbose: bool = True) -> pd.DataFrame:
    """Mateixa taula que `proact.build_visits`, des de les dades netejades."""
    base = Path(base)
    subjects = _read(base / "subjects.csv", COLMAP_SUBJECTS, optional=("gast_source",))
    if subjects["subject_id"].duplicated().any():
        raise ValueError("subjects.csv té pacients repetits: hauria de tenir una fila per pacient.")
    subjects["died"] = subjects["died"].astype(str).str.strip().str.lower().isin({"true", "1", "1.0", "yes"})

    v = _read(base / "visits_long.csv", COLMAP_VISITS, optional=MEASURE_DAYS)
    if not set(MEASURE_DAYS) <= set(v.columns):
        print("[processed] ⚠ dades generades amb la versió antiga de src/cleaning: hi pot haver mesures "
              "posteriors a la visita. Torna-les a generar amb scripts/clean_proact.py")
    v = _add_weight(v)
    n_raw = len(v)
    v = v.merge(subjects, on="subject_id", how="left", validate="many_to_one")
    v["died"] = v["died"].eq(True)
    v["gastrostomy"] = v["days"] >= v["gast_time"]              # NaN -> False

    others = v[[c for c in ITEMS if c != "q5_cutting"]].notna().all(axis=1)
    no_q5 = others & v["q5_cutting"].isna()
    keep = others & (v["q5_cutting"].notna() | v["gastrostomy"])
    _warn_false_gastrostomies(v)
    if verbose:
        _report(v, keep, others, no_q5, n_raw)
    v = v[keep].copy()

    v["is_alsfrs_r"] = True
    v["months_from_onset"] = v["days_from_onset"] / DAYS_PER_MONTH
    v["death_months_from_onset"] = (v["death_days"] - v["onset_days"]) / DAYS_PER_MONTH
    v["gastrostomy_months_from_onset"] = (v["gast_time"] - v["onset_days"]) / DAYS_PER_MONTH
    v = add_scores(v)
    v = v.drop(columns=["days_from_onset", "height_cm", "gast_time", "gast_event", "gast_source"], errors="ignore")
    return v.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)


def _warn_false_gastrostomies(v: pd.DataFrame) -> None:
    """Dades generades quan qualsevol 5b comptava com a gastrostomia, encara que també hi hagués el 5a."""
    if "gast_source" not in v:
        return
    first_5b = v[v["gast_source"].eq("alsfrs_q5b") & (v["days"] == v["gast_time"]) & v["q3_swallowing"].notna()]
    share = first_5b["q5_cutting"].notna().mean() if len(first_5b) else 0
    if share > 0.05:
        print(f"[processed] ⚠ GASTROSTOMIES FALSES: el {share:.0%} de les que venen del 5b també tenen el 5a omplert. "
              "Els resultats de PEG no són vàlids: torna a generar les dades amb scripts/clean_proact.py")


def _report(v: pd.DataFrame, keep: pd.Series, others: pd.Series, no_q5: pd.Series, n_raw: int) -> None:
    """Recomptes agregats per detectar problemes de les dades (cap valor de pacient)."""
    k = v[keep]
    last = k.groupby("subject_id")["days"].max()
    gast = k.groupby("subject_id")["gast_time"].first()
    unknown = v["gast_event"].isna()
    gap = k.groupby("subject_id")["days"].diff()
    same = k[ITEMS].fillna(-1).eq(k.groupby("subject_id")[ITEMS].shift().fillna(-2)).all(axis=1)
    n_pat = k["subject_id"].nunique()
    print(f"[processed] {n_raw} files -> {len(k)} visites amb ALSFRS-R de {n_pat} pacients "
          f"({k.loc[k['days_from_onset'].notna(), 'subject_id'].nunique()} "
          "amb data d'inici de símptomes)")
    print(f"[processed] gastrostomia visible en alguna visita: "
          f"{k.loc[k['gastrostomy'], 'subject_id'].nunique()} pacients")
    print(f"[processed] ⚠ gastrostomia posterior a l'última visita ALSFRS-R (cap visita la mostra): "
          f"{int((gast > last).sum())} pacients; "
          f"{int(((gast > last) & (gast <= last + GRACE_MONTHS * DAYS_PER_MONTH)).sum())} compten com a PEG "
          f"(<= {GRACE_MONTHS:g} mesos), la resta es censuren")
    print(f"[processed] ⚠ sense desenllaç calculat (gast_event buit): "
          f"{v.loc[unknown & others, 'subject_id'].nunique()} pacients amb ALSFRS-R; d'aquests, "
          f"{v.loc[unknown & no_q5, 'subject_id'].nunique()} tenen visites on només falta q5a "
          "(probable gastrostomia no etiquetada)")
    print(f"[processed] ⚠ visites amb els mateixos 12 ítems que l'anterior a <= {_REPEAT_DAYS} dies "
          f"(probable qüestionari repetit per la unió): {int((same & (gap <= _REPEAT_DAYS)).sum())}")
    for c in ("fvc_pct", "weight_change_pct", "bmi"):
        print(f"[processed] {c}: present a {k[c].notna().mean():.0%} de les visites")
