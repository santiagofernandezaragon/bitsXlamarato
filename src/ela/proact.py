"""Càrrega i harmonització de PRO-ACT.

Esperem els CSV de PRO-ACT a data/raw/proact/ (o a --data-dir): ALSFRS, ALSHISTORY,
DEATHDATA, DEMOGRAPHICS i, opcionals, FVC i VITALSIGNS. Els noms de fitxers i columnes que fem servir aquí són
els de la distribució pública habitual de PRO-ACT.
!!! VERIFICAR-HO quan arribin les dades: si canvien, només cal tocar els
    diccionaris COLMAP_* d'aquest fitxer.

Temps: a PRO-ACT tot és en dies relatius a l'inici de l'assaig ("*_Delta").
Convertim a mesos des de l'inici de símptomes: (delta - Onset_Delta) / 30.44.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .alsfrs import ITEMS, add_scores
from .config import PROACT_DIR

DAYS_PER_MONTH = 30.44

COLMAP_ALSFRS = {
    "subject_id": "subject_id",
    "alsfrs_delta": "days",
    "q1_speech": "q1_speech",
    "q2_salivation": "q2_salivation",
    "q3_swallowing": "q3_swallowing",
    "q4_handwriting": "q4_handwriting",
    "q5a_cutting_without_gastrostomy": "q5a",
    "q5b_cutting_with_gastrostomy": "q5b",
    "q6_dressing_and_hygiene": "q6_dressing",
    "q7_turning_in_bed": "q7_turning",
    "q8_walking": "q8_walking",
    "q9_climbing_stairs": "q9_stairs",
    "q10_respiratory": "q10_old_alsfrs_respiratory",  # ítem de l'ALSFRS antic (no R)
    "r_1_dyspnea": "q10_dyspnea",
    "r_2_orthopnea": "q11_orthopnea",
    "r_3_respiratory_insufficiency": "q12_resp_insufficiency",
}

COLMAP_HISTORY = {
    "subject_id": "subject_id",
    "onset_delta": "onset_days",
    "diagnosis_delta": "diagnosis_days",
    "site_of_onset": "site_of_onset",
}

COLMAP_DEATH = {
    "subject_id": "subject_id",
    "subject_died": "died",
    "death_days": "death_days",
}

COLMAP_DEMO = {
    "subject_id": "subject_id",
    "age": "age",
    "sex": "sex",
}

# Capacitat vital forçada: fins a 3 intents per visita. Ens quedem el millor (criteri clínic habitual).
COLMAP_FVC = {
    "subject_id": "subject_id",
    "forced_vital_capacity_delta": "days",
    "subject_liters_trial_1": "liters_1",
    "subject_liters_trial_2": "liters_2",
    "subject_liters_trial_3": "liters_3",
    "pct_of_normal_trial_1": "pct_1",
    "pct_of_normal_trial_2": "pct_2",
    "pct_of_normal_trial_3": "pct_3",
    "subject_normal": "normal_liters",
    "forced_vital_capacity_units": "units",
}

# Constants vitals: només pes i alçada (la resta no l'usem)
COLMAP_VITALS = {
    "subject_id": "subject_id",
    "vital_signs_delta": "days",
    "weight": "weight",
    "weight_units": "weight_units",
    "baseline_weight": "baseline_weight",
    "endpoint_weight": "endpoint_weight",
    "height": "height",
    "height_units": "height_units",
}

# Una mesura (FVC, pes) només s'assigna a una visita si és ANTERIOR o del mateix dia
# i com a molt d'aquests dies abans. Mai es fa servir una mesura posterior (fuita del futur).
MEASURE_TOLERANCE_DAYS = 92


def _read(name: str, base: Path, colmap: dict[str, str]) -> pd.DataFrame:
    """Llegeix el primer CSV que contingui `name` al nom i n'harmonitza les columnes."""
    base = Path(base)
    candidates = sorted(p for p in base.glob("*.csv") if name.lower() in p.name.lower())
    if not candidates:
        raise FileNotFoundError(f"No trobo cap CSV amb '{name}' a {base}")
    df = pd.read_csv(candidates[0], low_memory=False)
    df.columns = [c.strip().lower() for c in df.columns]
    present = {k: v for k, v in colmap.items() if k in df.columns}
    missing = sorted(set(colmap) - set(present))
    if missing:
        print(f"[proact] {candidates[0].name}: columnes no trobades {missing}")
    return df[list(present)].rename(columns=present)


def load_alsfrs(base: Path = PROACT_DIR) -> pd.DataFrame:
    """Una fila per visita amb els 12 ítems canònics + gastrostomy + is_alsfrs_r."""
    df = _read("ALSFRS", base, COLMAP_ALSFRS)
    for c in df.columns.drop("subject_id"):
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # Ítem 5: 5a (sense gastrostomia) o 5b (amb gastrostomia)
    q5a = df.get("q5a", pd.Series(np.nan, index=df.index))
    q5b = df.get("q5b", pd.Series(np.nan, index=df.index))
    df["q5_cutting"] = q5a.fillna(q5b)
    df["gastrostomy"] = q5b.notna() & q5a.isna()

    for c in ITEMS:
        if c not in df:
            df[c] = np.nan
    df["is_alsfrs_r"] = df[["q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"]].notna().all(axis=1)
    return add_scores(df.drop(columns=[c for c in ("q5a", "q5b") if c in df]))


def load_history(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("AlsHistory", base, COLMAP_HISTORY)
    for c in ("onset_days", "diagnosis_days"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    # Un pacient pot tenir diverses files: ens quedem la primera no nul·la per columna
    return df.groupby("subject_id", as_index=False).first()


def load_death(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("DeathData", base, COLMAP_DEATH)
    df["died"] = df["died"].astype(str).str.strip().str.lower().isin({"yes", "1", "true", "y"})
    df["death_days"] = pd.to_numeric(df.get("death_days"), errors="coerce")
    return df.groupby("subject_id", as_index=False).agg({"died": "max", "death_days": "min"})


def load_demographics(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("demographics", base, COLMAP_DEMO)
    df["age"] = pd.to_numeric(df.get("age"), errors="coerce")
    return df.groupby("subject_id", as_index=False).first()


def _num(df: pd.DataFrame, cols) -> pd.DataFrame:
    for c in cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def load_fvc(base: Path = PROACT_DIR, verbose: bool = True) -> pd.DataFrame:
    """Una fila per (pacient, dia) amb `fvc_pct` = millor intent en % del valor teòric.

    Si falta el % dels intents, es calcula com litres / Subject_Normal × 100.
    """
    df = _read("FVC", base, COLMAP_FVC)
    trials = [f"{k}_{i}" for k in ("liters", "pct") for i in (1, 2, 3)]
    df = _num(df, ["days", "normal_liters", *trials])
    pct = df[[c for c in ("pct_1", "pct_2", "pct_3") if c in df]].max(axis=1)
    liters = df[[c for c in ("liters_1", "liters_2", "liters_3") if c in df]].max(axis=1)
    units = df.get("units", pd.Series("", index=df.index)).astype(str).str.lower()
    liters = liters.where(~units.str.contains("ml"), liters / 1000)
    normal = df.get("normal_liters", pd.Series(np.nan, index=df.index))
    computed = (liters / normal * 100).where(normal > 0)
    n_from_pct = int(pct.notna().sum())
    fvc = pct.fillna(computed)
    if fvc.dropna().median() < 3:  # el % ve com a fracció (0,85) i no com a percentatge (85)
        fvc = fvc * 100
        if verbose:
            print("[proact] FVC: el % sembla una fracció; multiplicat per 100")
    fvc = fvc.where(fvc.between(5, 200))
    out = (df.assign(fvc_pct=fvc)[["subject_id", "days", "fvc_pct"]]
             .dropna().groupby(["subject_id", "days"], as_index=False)["fvc_pct"].max())
    if verbose:
        print(f"[proact] FVC: {len(out)} mesures vàlides de {out['subject_id'].nunique()} pacients "
              f"({n_from_pct} files amb % directe); mediana {out['fvc_pct'].median():.0f} %")
    return out


def load_vitals(base: Path = PROACT_DIR, verbose: bool = True) -> pd.DataFrame:
    """Una fila per (pacient, dia) amb `weight_kg` i `height_cm` (unitats harmonitzades)."""
    df = _read("VitalSigns", base, COLMAP_VITALS)
    df = _num(df, ["days", "weight", "baseline_weight", "endpoint_weight", "height"])
    w = df.get("weight", pd.Series(np.nan, index=df.index))
    for alt in ("baseline_weight", "endpoint_weight"):
        if alt in df:
            w = w.fillna(df[alt])
    wu = df.get("weight_units", pd.Series("", index=df.index)).astype(str).str.lower()
    w = w.where(~(wu.str.contains("lb") | wu.str.contains("pound")), w * 0.45359237)
    h = df.get("height", pd.Series(np.nan, index=df.index))
    hu = df.get("height_units", pd.Series("", index=df.index)).astype(str).str.lower()
    h = h.where(~hu.str.contains("in"), h * 2.54)          # inches
    h = h.where(~(h < 3), h * 100)                          # metres
    out = df.assign(weight_kg=w.where(w.between(25, 250)), height_cm=h.where(h.between(120, 220)))
    out = (out[["subject_id", "days", "weight_kg", "height_cm"]]
           .dropna(subset=["days"]).dropna(subset=["weight_kg", "height_cm"], how="all")
           .groupby(["subject_id", "days"], as_index=False).mean())
    if verbose:
        print(f"[proact] VitalSigns: {out['weight_kg'].notna().sum()} pesos de "
              f"{out.loc[out['weight_kg'].notna(), 'subject_id'].nunique()} pacients; "
              f"alçada per a {out.loc[out['height_cm'].notna(), 'subject_id'].nunique()} pacients")
    return out


def _attach_previous(visits: pd.DataFrame, meas: pd.DataFrame, col: str,
                     tolerance: float = MEASURE_TOLERANCE_DAYS) -> pd.DataFrame:
    """Afegeix a cada visita la mesura `col` més recent ANTERIOR o del mateix dia (mai posterior).

    També afegeix `<col>_days`, el dia de la mesura feta servir (per auditar-ho).
    """
    m = meas[["subject_id", "days", col]].dropna().rename(columns={"days": f"{col}_days"})
    m = m.astype({"subject_id": visits["subject_id"].dtype, f"{col}_days": float})
    left = visits.reset_index(drop=True).assign(_row=lambda d: np.arange(len(d)), _d=lambda d: d["days"].astype(float))
    merged = pd.merge_asof(left.dropna(subset=["_d"]).sort_values("_d"), m.sort_values(f"{col}_days"),
                           left_on="_d", right_on=f"{col}_days", by="subject_id",
                           direction="backward", tolerance=tolerance)
    merged = merged.set_index("_row")[[col, f"{col}_days"]]
    return left.join(merged, on="_row").drop(columns=["_row", "_d"])


def add_measurements(visits: pd.DataFrame, base: Path = PROACT_DIR, verbose: bool = True) -> pd.DataFrame:
    """Prioritat 3: afegeix `fvc_pct`, `weight_change_pct` i `bmi` a cada visita (sense mirar el futur).

    weight_change_pct: % de canvi respecte al PRIMER pes registrat del pacient (sempre anterior
                       o igual al pes que es fa servir a la visita). Negatiu = ha perdut pes.
    bmi              : pes a la visita / alçada² (l'alçada es considera constant: primera registrada).
    """
    v = visits
    try:
        v = _attach_previous(v, load_fvc(base, verbose), "fvc_pct")
    except FileNotFoundError as e:
        print(f"[proact] {e}")
    try:
        vit = load_vitals(base, verbose)
    except FileNotFoundError as e:
        print(f"[proact] {e}")
        return v
    vit = vit.sort_values(["subject_id", "days"])
    w = vit.dropna(subset=["weight_kg"])
    first_w = w.groupby("subject_id")["weight_kg"].first()
    height = vit.dropna(subset=["height_cm"]).groupby("subject_id")["height_cm"].first()
    v = _attach_previous(v, w, "weight_kg")
    first_w.index = first_w.index.astype(v["subject_id"].dtype)
    height.index = height.index.astype(v["subject_id"].dtype)
    base_w = v["subject_id"].map(first_w)
    v["weight_change_pct"] = (v["weight_kg"] - base_w) / base_w * 100
    h_m = v["subject_id"].map(height) / 100
    v["bmi"] = v["weight_kg"] / h_m ** 2
    if verbose:
        for c in ("fvc_pct", "weight_change_pct", "bmi"):
            if c in v:
                print(f"[proact] {c}: present a {v[c].notna().mean():.0%} de les visites")
    return v


def build_visits(base: Path = PROACT_DIR, only_alsfrs_r: bool = True,
                 measurements: bool = True, verbose: bool = True) -> pd.DataFrame:
    """Taula de visites amb temps des de l'inici de símptomes i dades del pacient.

    Columnes clau: subject_id, months_from_onset, items ALSFRS-R, scores, gastrostomy,
    site_of_onset, age, sex, died, death_months_from_onset
    i, si hi ha els fitxers FVC i VitalSigns, fvc_pct, weight_change_pct i bmi.
    """
    visits = load_alsfrs(base)
    if only_alsfrs_r:
        visits = visits[visits["is_alsfrs_r"]]
    hist = load_history(base)
    visits = visits.merge(hist, on="subject_id", how="left")
    visits["months_from_onset"] = (visits["days"] - visits["onset_days"]) / DAYS_PER_MONTH

    for loader in (load_demographics, load_death):
        try:
            visits = visits.merge(loader(base), on="subject_id", how="left")
        except FileNotFoundError as e:
            print(f"[proact] {e}")
    if "death_days" in visits:
        visits["death_months_from_onset"] = (visits["death_days"] - visits["onset_days"]) / DAYS_PER_MONTH
    if measurements:
        visits = add_measurements(visits, base, verbose)
    return visits.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)
