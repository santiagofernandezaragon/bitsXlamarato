"""Registre de parsers: una funció per cada un dels 17 CSV F_PROACT_*.csv.

Cada parser: llegeix el CSV, normalitza columnes a snake_case i retorna un
DataFrame tidy amb subject_id (int) i, quan aplica, delta_days (int, dies des
del dia 0 = randomització) i delta_months = delta_days / 30.44.

Afegir un document nou = registrar una funció nova amb @register("NOM").
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .common import (
    DELTA_MAX, DELTA_MIN, add_delta, bool_col, clamp_delta, clean_subject_id,
    num, read_csv, snake,
)
from .labs_map import ANALYTE_MAP, ANALYTE_UNIT_FACTOR, RANGES

PARSERS: dict[str, callable] = {}

GASTROSTOMY_RE = re.compile(r"gastrostom|feeding tube|\bpeg\b|percutaneous endoscopic", re.IGNORECASE)


def register(name: str):
    """Decorador: registra un parser pel CSV F_PROACT_<name>.csv."""
    def deco(fn):
        PARSERS[name] = fn
        return fn
    return deco


def parse_all(src_dir: Path) -> dict[str, pd.DataFrame]:
    """Executa tots els parsers registrats sobre el directori d'origen."""
    out = {}
    for name, fn in PARSERS.items():
        path = src_dir / f"F_PROACT_{name}.csv"
        if not path.exists():
            raise FileNotFoundError(f" Falta el fitxer {path}")
        out[name] = fn(path)
    return out


def one_row_per_subject(df: pd.DataFrame) -> pd.DataFrame:
    """Una fila per subjecte: primer valor no-Nul de cada columna."""
    return df.groupby("subject_id", as_index=False).first().reset_index(drop=True)


# ---------------------------------------------------------------- per-subjecte

@register("DEMOGRAPHICS")
def parse_demographics(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    age = num(df["age"])
    df["age"] = age.where(age.between(18, 100))          # 18-100; fora -> NA
    sex = df["sex"].astype(str).str.strip().str.lower()
    df["sex"] = sex.map({"male": "M", "m": "M", "female": "F", "f": "F"})
    race_flags = [c for c in df.columns if c.startswith("race_") and c not in ("race_other", "race_other_specify")]
    def pick_race(row):
        for c in race_flags:
            if str(row.get(c)).strip().lower() in ("1", "yes", "true"):
                return snake(c.replace("race_", ""))
        return None
    df["race"] = df.apply(pick_race, axis=1)
    keep = ["subject_id", "age", "sex", "ethnicity", "race"]
    return one_row_per_subject(df[[c for c in keep if c in df.columns]])


_BULBAR_RE = re.compile(r"\b(bulbar|mouth|speech|swallow\w*|tongue|jaw)\b")
_LIMB_RE = re.compile(r"\b(limbs?|arms?|forearms?|legs?|hands?|foot|feet|extremit(y|ies))\b")
_SPINAL_RE = re.compile(r"\b(trunk|back|spine|axial|neck)\b")


def site_from_location(loc) -> str | None:
    """Lloc d'inici a partir del text de la columna Location d'ALSHISTORY."""
    if not isinstance(loc, str):
        return None
    s = loc.lower().replace("_", " ")
    if _BULBAR_RE.search(s):
        return "Limb+Bulbar" if _LIMB_RE.search(s) else "Bulbar"
    return "Limb" if _LIMB_RE.search(s) else "Spinal" if _SPINAL_RE.search(s) else None


def _fill_site_from_location(df: pd.DataFrame) -> pd.DataFrame:
    """Omple site_of_onset amb Location NOMÉS als pacients sense cap dada explícita (columna o flags).

    ALSHISTORY pot tenir diverses files per pacient. Si les localitzacions es contradiuen (unes bulbars i
    altres no), no sabem quina va ser la primera i ho deixem buit. La columna Symptom no es fa servir:
    només permetria reconèixer símptomes bulbars (parla, deglució) i esbiaixaria els buits cap a espinal.
    """
    df = df.copy()
    by_patient = df["subject_id"]
    explicit = df["site_of_onset"].groupby(by_patient).transform("first")
    df["site_of_onset"] = explicit
    df["site_of_onset_source"] = pd.Series("explicit", index=df.index).where(explicit.notna())
    if "location" not in df.columns:
        return df
    loc = df["location"].map(site_from_location)
    loc = loc.astype(object).where(loc.notna(), None)
    bulbar = loc.str.contains("Bulbar").astype(float) if loc.notna().any() else pd.Series(np.nan, index=df.index)
    consistent = bulbar.groupby(by_patient).transform("nunique").eq(1)
    fill = explicit.isna() & consistent
    df.loc[fill, "site_of_onset"] = loc.groupby(by_patient).transform("first")[fill]
    df.loc[fill, "site_of_onset_source"] = "location"
    return df


@register("ALSHISTORY")
def parse_alshistory(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    raw = df["site_of_onset"].astype(str).str.lower()
    def norm_site(s):
        if not isinstance(s, str): return None
        if "bulbar" in s and "limb" in s: return "Limb+Bulbar"
        if "bulbar" in s: return "Bulbar"
        if "limb" in s: return "Limb"
        if "spin" in s: return "Spinal"
        if "other" in s: return "Other"
        return None
    df["site_of_onset"] = raw.map(norm_site)
    # fallback als flags quan la columna principal és buida
    def from_flags(row):
        if isinstance(row["site_of_onset"], str):
            return row["site_of_onset"]
        def flag(c):
            return str(row.get(c)).strip().lower() in ("1", "yes", "true")
        if flag("site_of_onset_limb_and_bulbar"): return "Limb+Bulbar"
        if flag("site_of_onset_bulbar"): return "Bulbar"
        if flag("site_of_onset_limb"): return "Limb"
        if flag("site_of_onset_spine"): return "Spinal"
        if flag("site_of_onset_other"): return "Other"
        return None
    df["site_of_onset"] = df.apply(from_flags, axis=1)
    df = _fill_site_from_location(df)
    df["onset_delta"] = num(df["onset_delta"])
    dg = num(df["diagnosis_delta"])
    df["diagnosis_delta"] = dg.where(dg.between(-3650, 730))  # fora de rang -> NA
    df["delay_diagnosis_days"] = df["diagnosis_delta"] - df["onset_delta"]
    df["disease_duration"] = num(df["disease_duration"])
    keep = ["subject_id", "site_of_onset", "site_of_onset_source", "onset_delta", "diagnosis_delta",
            "delay_diagnosis_days", "disease_duration"]
    return one_row_per_subject(df[keep])


@register("ELESCORIAL")
def parse_elescorial(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    return one_row_per_subject(df[["subject_id", "el_escorial"]])


@register("FAMILYHISTORY")
def parse_familyhistory(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df["family_hx_als_mutation"] = bool_col(df["family_hx_of_als_mutation"])
    df["family_hx_neuro_disease"] = bool_col(df["family_hx_of_neuro_disease"])
    return one_row_per_subject(df[["subject_id", "family_hx_als_mutation", "family_hx_neuro_disease"]])


@register("RILUZOLE")
def parse_riluzole(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df["used_riluzole"] = bool_col(df["subject_used_riluzole"])
    return one_row_per_subject(df[["subject_id", "used_riluzole"]])


@register("TREATMENT")
def parse_treatment(path: Path) -> pd.DataFrame:
    # study_arm només informació d'assaig, mai feature
    df = clean_subject_id(read_csv(path))
    return one_row_per_subject(df[["subject_id", "study_arm"]])


@register("DEATHDATA")
def parse_deathdata(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df["died"] = bool_col(df["subject_died"])
    df["death_days"] = num(df["death_days"])
    g = df.groupby("subject_id").agg(
        died=("died", "any"),
        death_days=("death_days", "min"),
    )
    return g.reset_index()


# ---------------------------------------------------------------- longitudinals

_QCOLS = {
    "q1_speech": "q1", "q2_salivation": "q2", "q3_swallowing": "q3",
    "q4_handwriting": "q4", "q5a_cutting_without_gastrostomy": "q5a",
    "q5b_cutting_with_gastrostomy": "q5b",
    "q6_dressing_and_hygiene": "q6", "q7_turning_in_bed": "q7",
    "q8_walking": "q8", "q9_climbing_stairs": "q9", "q10_respiratory": "q10",
    "r_1_dyspnea": "r_1", "r_2_orthopnea": "r_2", "r_3_respiratory_insufficiency": "r_3",
}

@register("ALSFRS")
def parse_alsfrs(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "alsfrs_delta")
    df = clamp_delta(df)
    out = df[["subject_id", "delta_days", "delta_months"]].copy()
    for src, dst in _QCOLS.items():
        v = num(df[src])
        out[dst] = v.where(v.between(0, 4))          # Q vàlids 0-4; fora -> NA
    out["alsfrs_total"] = num(df["alsfrs_total"]).where(num(df["alsfrs_total"]).between(0, 40))   # ALSFRS antic, NO barrejar
    rt = num(df["alsfrs_r_total"])
    out["alsfrs_r_total"] = rt.where(rt.between(0, 48))  # ALSFRS-R 0-48
    # q5b es conserva AQUÍ només per construir l'outcome; mai entra a features (anti-leakage)
    return out


def _best_pct(df: pd.DataFrame, pct_prefix: str, liters_prefix: str, normal_col: str) -> pd.Series:
    """Millor intent = màxim pct_of_Normal vàlid (0 o >120 -> NA); si falta el pct,
    es calcula com subject_liters / subject_normal * 100 (també amb rang vàlid)."""
    normal = num(df[normal_col]) if normal_col in df.columns else pd.Series(np.nan, index=df.index)
    best = None
    for t in (1, 2, 3):
        pct_c, lit_c = f"{pct_prefix}_trial_{t}", f"{liters_prefix}_trial_{t}"
        cand = []
        if pct_c in df.columns:
            v = num(df[pct_c])
            cand.append(v.where(~((v == 0) | (v > 120))))
        if lit_c in df.columns:
            calc = num(df[lit_c]) / normal * 100
            cand.append(calc.where(calc.between(0.1, 120)))
        if cand:
            v = pd.concat(cand, axis=1).max(axis=1)
            best = v if best is None else pd.concat([best, v], axis=1).max(axis=1)
    if best is None:
        return pd.Series(np.nan, index=df.index)
    return best


@register("FVC")
def parse_fvc(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "forced_vital_capacity_delta")
    df = clamp_delta(df)
    out = df[["subject_id", "delta_days", "delta_months"]].copy()
    out["fvc_pct"] = _best_pct(df, "pct_of_normal", "subject_liters", "subject_normal")
    lit = pd.concat([num(df[c]) for c in df.columns if c.startswith("subject_liters_trial")], axis=1)
    out["fvc_liters"] = lit.max(axis=1) if lit.shape[1] else np.nan
    out["fvc_subject_normal"] = num(df["subject_normal"])
    return out


@register("SVC")
def parse_svc(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "slow_vital_capacity_delta")
    df = clamp_delta(df)
    out = df[["subject_id", "delta_days", "delta_months"]].copy()
    out["svc_pct"] = _best_pct(df, "pct_of_normal", "subject_liters", "subject_normal")
    return out


@register("VITALSIGNS")
def parse_vitalsigns(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "vital_signs_delta")
    df = clamp_delta(df)
    out = df[["subject_id", "delta_days", "delta_months"]].copy()

    w = num(df["weight"]); wu = df["weight_units"].astype(str).str.strip().str.lower()
    is_lb = wu.str.contains("pound") | wu.str.fullmatch(r"lb")
    is_g = wu.str.contains("gram") & ~wu.str.contains("kilogram")   # grams (no kilograms!)
    wkg = np.where(is_lb, w * 0.453592,
          np.where(is_g, w / 1000.0, w))   # kg per defecte
    out["weight_kg"] = pd.Series(wkg, index=df.index).where(pd.Series(wkg, index=df.index).between(30, 250))

    h = num(df["height"]); hu = df["height_units"].astype(str).str.strip().str.lower()
    hcm = np.where(hu.str.contains("inch"), h * 2.54,
          np.where(h < 100, h * 2.54, h))                     # <100 -> assumim polzades
    hcm = np.where(h == 0, np.nan, hcm)                        # 0 -> NA
    hser = pd.Series(hcm, index=df.index)
    out["height_cm"] = hser.where(hser.between(100, 250))

    out["bmi"] = out["weight_kg"] / (out["height_cm"] / 100) ** 2   # només amb alçada vàlida
    out["pulse"] = num(df["pulse"])
    out["respiratory_rate"] = num(df["respiratory_rate"])
    out["bp_systolic"] = num(df["blood_pressure_systolic"])
    out["bp_diastolic"] = num(df["blood_pressure_diastolic"])
    return out


@register("LABS")
def parse_labs(path: Path) -> pd.DataFrame:
    """El fitxer gran: format llarg -> analít canònic amb unitats unificades."""
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "laboratory_delta")
    df = clamp_delta(df)
    key = df["test_name"].astype(str).str.strip().str.lower()
    mapped = key.map(lambda k: ANALYTE_MAP.get(k))
    df = df[mapped.notna()].copy()
    df["analyte"] = [m[0] for m in mapped[mapped.notna()]]
    df["unit_std"] = [m[1] for m in mapped[mapped.notna()]]
    df["test_name_raw"] = df["test_name"]
    df["value"] = num(df["test_result"])
    # conversió d'unitats: específica per (analít, unitat); si no, factor 1 (mateixa unitat)
    u = df["test_unit"].astype(str).str.strip()
    factors = []
    for a, unit, v in zip(df["analyte"], u, df["value"]):
        f = ANALYTE_UNIT_FACTOR.get((a, unit), 1.0)
        factors.append(f)
    df["value"] = df["value"] * pd.Series(factors, index=df.index)
    df["unit_std"] = [ANALYTE_MAP[k][1] for k in key[mapped.notna()]]
    # filtre d'outliers per rangs clínics
    lo = df["analyte"].map(lambda a: RANGES.get(a, (None, None))[0])
    hi = df["analyte"].map(lambda a: RANGES.get(a, (None, None))[1])
    ok = (df["value"] >= lo) & (df["value"] <= hi)
    df = df[ok | df["value"].isna()]
    return df[["subject_id", "delta_days", "delta_months", "analyte", "value", "unit_std", "test_name_raw"]].reset_index(drop=True)


@register("NEUROFILAMENT")
def parse_neurofilament(path: Path) -> pd.DataFrame:
    """Només SERUM NfL, amb nfl_log."""
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "collection_delta")
    df = clamp_delta(df)
    serum = df["matrix"].astype(str).str.strip().str.upper().eq("SERUM")
    nfl = df["analyte"].astype(str).str.contains("neurofilament light", case=False)
    df = df[serum & nfl].copy()
    df["nfl"] = num(df["result"])
    df.loc[df["nfl"] <= 0, "nfl"] = np.nan
    df["nfl_log"] = np.log(df["nfl"])
    df["nfl_unit"] = df["unit"]
    return df[["subject_id", "delta_days", "delta_months", "nfl", "nfl_log", "nfl_unit"]].reset_index(drop=True)


def _parse_strength(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "ms_delta")
    df = clamp_delta(df)
    out = df[["subject_id", "delta_days", "delta_months"]].copy()
    out["test_name"] = df["test_name"]
    out["test_category"] = df.get("test_category")
    out["test_location"] = df.get("test_location")
    out["test_laterality"] = df.get("test_laterality")
    out["test_result"] = num(df["test_result"])
    out["test_unit"] = df["test_unit"]
    if "dominant_hand" in df.columns:
        out["dominant_hand"] = df["dominant_hand"]
    return out


@register("MUSCLESTRENGTH")
def parse_musclestrength(path: Path) -> pd.DataFrame:
    return _parse_strength(path)


@register("HANDGRIPSTRENGTH")
def parse_handgrip(path: Path) -> pd.DataFrame:
    return _parse_strength(path)


@register("ADVERSEEVENTS")
def parse_adverseevents(path: Path) -> pd.DataFrame:
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "start_date_delta")
    df["end_date_delta"] = num(df["end_date_delta"])
    terms = df[["preferred_term", "lowest_level_term"]].fillna("").astype(str).agg(" ".join, axis=1)
    df["is_gastrostomy"] = terms.str.contains(GASTROSTOMY_RE)
    keep = ["subject_id", "delta_days", "delta_months", "preferred_term", "lowest_level_term",
            "severity", "outcome", "end_date_delta", "is_gastrostomy"]
    return df[keep].reset_index(drop=True)


@register("CONMEDS")
def parse_conmeds(path: Path) -> pd.DataFrame:
    # No és una sèrie clínica: es parseja però no s'exporta com a sèrie (vegeu README)
    df = clean_subject_id(read_csv(path))
    df = add_delta(df, "start_delta")
    df["stop_delta"] = num(df["stop_delta"])
    keep = ["subject_id", "delta_days", "delta_months", "medication_coded",
            "stop_delta", "dose", "unit", "frequency", "route"]
    return df[[c for c in keep if c in df.columns]].reset_index(drop=True)
