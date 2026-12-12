"""Càrrega i harmonització de PRO-ACT.

Esperem els CSV de PRO-ACT a data/raw/proact/ (o a --data-dir): ALSFRS, ALSHISTORY,
DEATHDATA, DEMOGRAPHICS i, opcionals, FVC i VITALSIGNS. També s'accepta l'exportació netejada
de src/cleaning (`build_visits_processed`). Els noms de fitxers i columnes que fem servir aquí són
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
from .features import GRACE_MONTHS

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
    """Omple cada fila amb l'últim valor ANTERIOR o igual del pacient (mai del futur).

    També afegeix `<col>_days`, el dia de la mesura feta servir (els pendents el necessiten).
    """
    df = df.sort_values(["subject_id", "delta_days"]).copy()
    g = df.groupby("subject_id", sort=False)
    for c in cols:
        when = df["delta_days"].where(df[c].notna())
        last_val, last_when = g[c].ffill(), when.groupby(df["subject_id"]).ffill()
        recent = df["delta_days"] - last_when <= max_days
        df[c], df[f"{c}_days"] = last_val.where(recent), last_when.where(recent)
    return df


def _has_alsfrs(d: Path) -> bool:
    """Hi ha l'ALSFRS original de debò? Sense `git lfs pull`, els CSV de datasets/ són punters de text."""
    files = sorted(p for p in d.glob("*.csv") if "alsfrs" in p.name.lower()) if d.is_dir() else []
    if not files:
        return False
    with files[0].open(encoding="utf-8-sig") as f:
        return "subject_id" in f.readline().lower()


def gastrostomy_times(base: Path, raw_dirs: tuple[Path, ...] | None = None) -> pd.Series | None:
    """Primer dia (relatiu al dia 0) amb gastrostomia confirmada, per pacient.

    Mínim entre:
      - la primera visita de l'ALSFRS ORIGINAL amb l'ítem 5b respost i el 5a buit (la definició
        del repte; el 5b amb el 5a també respost sol ser un valor de farciment de l'assaig), i
      - el primer esdeveniment advers de gastrostomia d'events.csv (si hi és).
    Retorna None si no troba l'ALSFRS original: llavors es fa servir subjects.gast_time.
    """
    from .config import PROACT_RAW_FILES
    raw_dirs = (PROACT_RAW_FILES, PROACT_DIR) if raw_dirs is None else raw_dirs
    src = next((Path(d) for d in raw_dirs if _has_alsfrs(Path(d))), None)
    if src is None:
        print("[proact] AVÍS: no trobo l'ALSFRS original; uso subjects.gast_time. Només és correcte si "
              "l'exportació s'ha generat amb el src/cleaning actual (5b respost I 5a buit)")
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


def _read_processed(path: Path, columns: set[str]) -> pd.DataFrame:
    """Només les columnes que fem servir: ni laboratori ni res que no sigui al Contracte A."""
    return pd.read_csv(path, usecols=lambda c: c in columns, low_memory=False)


def build_visits_processed(base: Path, only_alsfrs_r: bool = True, verbose: bool = True,
                           raw_dirs: tuple[Path, ...] | None = None) -> pd.DataFrame:
    """Com `build_visits`, però per a l'exportació netejada (visits_long.csv + subjects.csv).

    - q5b no hi és (anti-fuita): la gastrostomia es data amb `gastrostomy_times` (5b respost
      SENSE 5a a l'ALSFRS original, o esdeveniment advers d'events.csv), i NO amb
      subjects.gast_time, que compta el 5b encara que el 5a també estigui respost.
    - Totals i subescales es RECALCULEN a partir dels ítems: el total exportat inclou el valor
      amagat de q5b quan falta q5a.
    - fvc_pct, pes i IMC es prenen de l'última mesura anterior (<= 3 mesos), també de files
      sense ALSFRS; weight_change_pct = canvi respecte al primer pes del pacient.
    - Una gastrostomia amb data posterior a l'última visita no es veu a cap fila: la data queda a
      `gastrostomy_months_from_onset` perquè `features.event_times` la pugui comptar.

    raw_dirs: on buscar l'ALSFRS original (vegeu `gastrostomy_times`); () = no buscar-lo.
    """
    base = Path(base)
    v = _read_processed(base / "visits_long.csv", {
        "subject_id", "delta_days", "height_cm", "fvc_pct_days", "weight_kg_days",
        *COLMAP_PROCESSED_ITEMS, *CARRY_FORWARD})
    s = _read_processed(base / "subjects.csv", {
        "subject_id", "onset_delta", "diagnosis_delta", "site_of_onset", "age", "sex",
        "died", "death_days", "gast_time"})
    n_raw = len(v)

    if "fvc_pct_days" not in v:   # exportacions noves ja ho fan (amb *_days <= visita, <= 92 dies)
        print("[proact] AVÍS: exportació generada amb la versió antiga de src/cleaning: hi pot haver mesures "
              "fins a 15 dies posteriors a la visita. Torna-la a generar amb scripts/clean_proact.py")
        v = _carry_forward(v, [c for c in CARRY_FORWARD if c in v], CARRY_FORWARD_MAX_DAYS).drop(
            columns="bmi_days", errors="ignore")
    v = v.sort_values(["subject_id", "delta_days"])
    if {"weight_kg", "height_cm"} <= set(v.columns):     # l'alçada sol constar només a la visita basal
        h_m = v.groupby("subject_id")["height_cm"].transform("first") / 100
        v["bmi"] = v.get("bmi", pd.Series(np.nan, index=v.index)).fillna(v["weight_kg"] / h_m ** 2)
    v = v.drop(columns="height_cm", errors="ignore")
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
    v = v.merge(subj[[c for c in keep if c in subj]], on="subject_id", how="left", validate="many_to_one")

    gt = gastrostomy_times(base, raw_dirs)
    if gt is not None:
        v = v.drop(columns=["gast_time"]).merge(gt.rename("gast_time"), on="subject_id", how="left")
    v["gastrostomy"] = (v["days"] >= v["gast_time"]).where(v["gast_time"].notna(), False).astype(bool)
    v["died"] = v["died"].astype(str).str.strip().str.lower().isin({"true", "1", "1.0", "yes", "y"})
    v["months_from_onset"] = (v["days"] - v["onset_days"]) / DAYS_PER_MONTH
    v["death_months_from_onset"] = (v["death_days"] - v["onset_days"]) / DAYS_PER_MONTH
    v["gastrostomy_months_from_onset"] = (v["gast_time"] - v["onset_days"]) / DAYS_PER_MONTH
    _check_gastrostomies(v)
    if verbose:
        _report_processed(v, n_raw)
    v = v.drop(columns=["gast_time"])
    return v.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)


def _check_gastrostomies(v: pd.DataFrame) -> None:
    """Avisa si gast_time encara compta el 5b quan el 5a també està respost (exportacions antigues)."""
    first = v[v["days"].eq(v["gast_time"])]
    share = first["q5_cutting"].notna().mean() if len(first) else 0.0
    if share > 0.05:
        print(f"[proact] ⚠ GASTROSTOMIES FALSES: al {share:.0%} de les visites amb la primera gastrostomia també hi ha "
              "el 5a. Els resultats de PEG no són vàlids: torna a generar les dades amb scripts/clean_proact.py")


def _report_processed(v: pd.DataFrame, n_raw: int) -> None:
    """Recomptes agregats per detectar problemes de les dades (cap valor de pacient)."""
    g = v.groupby("subject_id")
    last, gast = g["days"].max(), g["gast_time"].first()
    late = gast > last
    print(f"[proact] {n_raw} files -> {len(v)} visites amb ALSFRS-R de {v['subject_id'].nunique()} pacients "
          f"({v.loc[v['onset_days'].notna(), 'subject_id'].nunique()} amb data d'inici de símptomes)")
    print(f"[proact] gastrostomia visible en alguna visita: {v.loc[v['gastrostomy'], 'subject_id'].nunique()} "
          f"pacients; posterior a l'última visita: {int(late.sum())}, dels quals "
          f"{int((late & (gast <= last + GRACE_MONTHS * DAYS_PER_MONTH)).sum())} compten com a PEG "
          f"(<= {GRACE_MONTHS:g} mesos)")
    print("[proact] " + "; ".join(f"{c}: present a {v[c].notna().mean():.0%} de les visites"
                                  for c in ("fvc_pct", "weight_change_pct", "bmi") if c in v))


def build_visits(base: Path = PROACT_DIR, only_alsfrs_r: bool = True,
                 measurements: bool = True, verbose: bool = True) -> pd.DataFrame:
    """Taula de visites amb temps des de l'inici de símptomes i dades del pacient.

    Columnes clau: subject_id, months_from_onset, items ALSFRS-R, scores, gastrostomy,
    site_of_onset, age, sex, died, death_months_from_onset
    i, si hi ha els fitxers FVC i VitalSigns, fvc_pct, weight_change_pct i bmi.
    Accepta els CSV originals de PRO-ACT o l'exportació netejada (`is_processed`).
    """
    if is_processed(base):
        print(f"[proact] exportació netejada a {base}")
        return build_visits_processed(base, only_alsfrs_r, verbose)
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
