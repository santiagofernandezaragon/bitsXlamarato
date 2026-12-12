"""Càrrega i harmonització de PRO-ACT.

Esperem els CSV de PRO-ACT a data/raw/proact/ (ALSFRS, ALSHISTORY, DEATHDATA,
DEMOGRAPHICS, FVC, ...). Els noms de fitxers i columnes que fem servir aquí són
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


def _read(name: str, base: Path, colmap: dict[str, str]) -> pd.DataFrame:
    """Llegeix el primer CSV que contingui `name` al nom i n'harmonitza les columnes."""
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


def is_processed(base: Path) -> bool:
    """True si `base` conté l'exportació netejada (visits_long.csv + subjects.csv)."""
    return (Path(base) / "visits_long.csv").exists() and (Path(base) / "subjects.csv").exists()


# Exportació netejada (data/proact_processed): noms d'ítems -> noms canònics
COLMAP_PROCESSED_ITEMS = {
    "q1": "q1_speech", "q2": "q2_salivation", "q3": "q3_swallowing", "q4": "q4_handwriting",
    "q5a": "q5_cutting", "q6": "q6_dressing", "q7": "q7_turning", "q8": "q8_walking",
    "q9": "q9_stairs", "q10": "q10_old_alsfrs_respiratory",
    "r_1": "q10_dyspnea", "r_2": "q11_orthopnea", "r_3": "q12_resp_insufficiency",
}
# Mesures que no es prenen a cada visita de l'ALSFRS: s'arrosseguen des del passat
CARRY_FORWARD = ["fvc_pct", "weight_kg", "bmi"]
CARRY_FORWARD_MAX_DAYS = 92   # com a molt ~3 mesos d'antiguitat


def _carry_forward(df: pd.DataFrame, cols: list[str], max_days: float) -> pd.DataFrame:
    """Omple cada fila amb l'últim valor ANTERIOR o igual del pacient (mai del futur)."""
    df = df.sort_values(["subject_id", "delta_days"]).copy()
    g = df.groupby("subject_id", sort=False)
    for c in cols:
        when = df["delta_days"].where(df[c].notna())
        last_val, last_when = g[c].ffill(), when.groupby(df["subject_id"]).ffill()
        df[c] = last_val.where(df["delta_days"] - last_when <= max_days)
    return df


def gastrostomy_times(base: Path, raw_dirs: tuple[Path, ...] | None = None) -> pd.Series | None:
    """Primer dia (relatiu al dia 0) amb gastrostomia confirmada, per pacient.

    Mínim entre:
      - la primera visita de l'ALSFRS ORIGINAL amb l'ítem 5b respost i el 5a buit (la definició
        del repte; el 5b amb el 5a també respost sol ser un valor de farciment de l'assaig), i
      - el primer esdeveniment advers de gastrostomia d'events.csv (si hi és).
    Retorna None si no troba l'ALSFRS original: llavors es fa servir subjects.gast_time.
    """
    from .config import PROACT_RAW_FILES
    raw_dirs = raw_dirs or (PROACT_RAW_FILES, PROACT_DIR)
    src = next((Path(d) for d in raw_dirs if Path(d).is_dir()
                and any("alsfrs" in p.name.lower() for p in Path(d).glob("*.csv"))), None)
    if src is None:
        print("[proact] AVÍS: no trobo l'ALSFRS original; uso subjects.gast_time, que compta el 5b "
              "encara que hi hagi 5a (etiqueta de PEG amb soroll)")
        return None
    cols = {"subject_id": "subject_id", "alsfrs_delta": "days",
            "q5a_cutting_without_gastrostomy": "q5a", "q5b_cutting_with_gastrostomy": "q5b"}
    a = _read("ALSFRS", src, cols)
    a = a.apply(pd.to_numeric, errors="coerce")
    q5b = a[a["q5b"].notna() & a["q5a"].isna()].groupby("subject_id")["days"].min()
    times = [q5b]
    ev = Path(base) / "events.csv"
    if ev.exists():
        e = pd.read_csv(ev, usecols=["subject_id", "delta_days"])
        times.append(e.groupby("subject_id")["delta_days"].min())
    out = pd.concat(times, axis=1).min(axis=1)
    out.index.name = "subject_id"
    print(f"[proact] gastrostomia: {len(out)} pacients (5b sense 5a a {src.name}/ + esdeveniments adversos)")
    return out


def build_visits_processed(base: Path, only_alsfrs_r: bool = True) -> pd.DataFrame:
    """Com `build_visits`, però per a l'exportació netejada (visits_long.csv + subjects.csv).

    - q5b no hi és (anti-fuita): la gastrostomia es data amb `gastrostomy_times` (5b respost
      SENSE 5a a l'ALSFRS original, o esdeveniment advers d'events.csv), i NO amb
      subjects.gast_time, que compta el 5b encara que el 5a també estigui respost.
    - Totals i subescales es RECALCULEN a partir dels ítems: el total exportat inclou el valor
      amagat de q5b quan falta q5a.
    - fvc_pct, pes i IMC es prenen de l'última mesura anterior (<= 3 mesos), també de files
      sense ALSFRS; weight_change_pct = canvi respecte al primer pes del pacient.
    """
    base = Path(base)
    v = pd.read_csv(base / "visits_long.csv", low_memory=False)
    s = pd.read_csv(base / "subjects.csv", low_memory=False)

    if "fvc_pct_days" not in v:   # exportacions noves ja ho fan (amb *_days <= visita, <= 92 dies)
        v = _carry_forward(v, [c for c in CARRY_FORWARD if c in v], CARRY_FORWARD_MAX_DAYS)
    if "weight_kg" in v:
        first_w = v.groupby("subject_id")["weight_kg"].transform("first")
        v["weight_change_pct"] = 100 * (v["weight_kg"] - first_w) / first_w

    v = v.rename(columns=COLMAP_PROCESSED_ITEMS).rename(columns={"delta_days": "days"})
    v = v.drop(columns=[c for c in v.columns if c == "alsfrs_r_total" or c.endswith("_subscore")])
    for c in ITEMS:
        if c not in v:
            v[c] = np.nan
    v["is_alsfrs_r"] = v[["q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"]].notna().all(axis=1)
    has_alsfrs = v[ITEMS + ["q10_old_alsfrs_respiratory"]].notna().any(axis=1)
    v = v[v["is_alsfrs_r"]] if only_alsfrs_r else v[has_alsfrs]
    v = add_scores(v)

    subj = s.rename(columns={"onset_delta": "onset_days", "diagnosis_delta": "diagnosis_days"})
    keep = ["subject_id", "onset_days", "diagnosis_days", "site_of_onset", "age", "sex",
            "died", "death_days", "gast_time"]
    v = v.merge(subj[[c for c in keep if c in subj]], on="subject_id", how="left")

    gt = gastrostomy_times(base)
    if gt is not None:
        v = v.drop(columns=["gast_time"]).merge(gt.rename("gast_time"), on="subject_id", how="left")
    v["gastrostomy"] = (v["days"] >= v["gast_time"]).where(v["gast_time"].notna(), False).astype(bool)
    v["died"] = v["died"].astype(str).str.strip().str.lower().isin({"true", "1", "1.0", "yes", "y"})
    v["months_from_onset"] = (v["days"] - v["onset_days"]) / DAYS_PER_MONTH
    v["death_months_from_onset"] = (v["death_days"] - v["onset_days"]) / DAYS_PER_MONTH
    v = v.drop(columns=["gast_time"])
    return v.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)


def build_visits(base: Path = PROACT_DIR, only_alsfrs_r: bool = True) -> pd.DataFrame:
    """Taula de visites amb temps des de l'inici de símptomes i dades del pacient.

    Columnes clau: subject_id, months_from_onset, items ALSFRS-R, scores, gastrostomy,
    site_of_onset, age, sex, died, death_months_from_onset.
    Accepta els CSV originals de PRO-ACT o l'exportació netejada (`is_processed`).
    """
    if is_processed(base):
        print(f"[proact] exportació netejada a {base}")
        return build_visits_processed(base, only_alsfrs_r)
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
    return visits.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)
