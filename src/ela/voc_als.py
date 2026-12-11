"""Càrrega de VOC-ALS (Dubbioso et al., Scientific Data 2024; Synapse syn53009474).

Estructura real (comprovada amb l'Excel descarregat):
    VOC-ALS.xlsx, full 'VOC-ALS_Data': la fila 1 és 'Column-N'; la capçalera real és la fila 2.
                  Els valors buits són '-'. Una fila per participant (102 ALS + 51 HC).
                  Fulls extra: 'Legend', 'Cantagallo_Questionnaire'.
    Àudios en 8 carpetes: phonationA/E/I/O/U, rhythmPA/TA/KA (WAV 8 kHz, 16 bit).

Característiques acústiques ja calculades (Praat): meanF0Hz, stdevF0Hz, HNR, localJitter,
localShimmer × 11 tasques. A part de les 8 tasques publicades, n'hi ha 3 de parla contínua
(monologue, reading, weekdays) SENSE àudio publicat.

Per al repte (R1), la veu ens interessa com a SENYAL DE LA DEGLUCIÓ:
targets derivats a `add_targets`.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import ROOT, VOC_ALS_DIR

VOWELS = ["A", "E", "I", "O", "U"]
DDK = ["PA", "TA", "KA"]
SPEECH = ["monologue", "reading", "weekdays"]          # sense àudio publicat
ACOUSTIC_MEASURES = ["meanF0Hz", "stdevF0Hz", "HNR", "localJitter", "localShimmer"]

# Columnes de l'Excel -> noms canònics d'`ela.alsfrs`
ALSFRS_MAP = {
    "ALSFRS-R_SpeechSubscore": "q1_speech",
    "ALSFRS-R_SalivationSubscore": "q2_salivation",
    "ALSFRS-R_SwallowingSubscore": "q3_swallowing",
    "ALSFRS-R_HandwritingSubscore": "q4_handwriting",
    "ALSFRS-R_DressingHygieneSubscore": "q6_dressing",
    "ALSFRS-R_TurningBedSubscore": "q7_turning",
    "ALSFRS-R_WalkingSubscore": "q8_walking",
    "ALSFRS-R_ClimbingStairsSubscore": "q9_stairs",
    "ALSFRS-R_DyspneaSubscore": "q10_dyspnea",
    "ALSFRS-R_OrthopneaSubscore": "q11_orthopnea",
    "ALSFRS-R_BreathingInsufficiencySubscore": "q12_resp_insufficiency",
}
Q5A, Q5B = "ALSFRS-R_CuttingFoodSubscore", "ALSFRS-R_CuttingFoodWithGastrostomySubscore"


def acoustic_columns(tasks: list[str] | None = None) -> list[str]:
    """Noms de columnes acústiques, p.ex. acoustic_columns(VOWELS + DDK) per a les 40 publicades."""
    tasks = tasks if tasks is not None else VOWELS + DDK + SPEECH
    return [f"{m}_{t}" for t in tasks for m in ACOUSTIC_MEASURES]


def _find_xlsx(base: Path) -> Path:
    for cand in [*sorted(base.glob("*.xlsx")), ROOT / "VOC-ALS.xlsx"]:
        if cand.exists():
            return cand
    raise FileNotFoundError(f"No trobo VOC-ALS.xlsx a {base} ni a l'arrel del repo")


def load_metadata(base: Path = VOC_ALS_DIR, verbose: bool = True) -> pd.DataFrame:
    """Una fila per participant, amb noms de columnes nets i ítems ALSFRS-R canònics."""
    xlsx = _find_xlsx(base)
    df = pd.read_excel(xlsx, sheet_name="VOC-ALS_Data", header=1, na_values=["-", " -", "- "])
    df.columns = [str(c).strip() for c in df.columns]
    df = df.rename(columns={"ID": "subject_id", "Age (years)": "age", "Sex": "sex",
                            "Category": "category", "FVC%": "fvc_pct",
                            "ALSFRS-R_TotalScore": "alsfrs_r_total_reported",
                            "ProgressionRate": "progression_rate"})
    for c in ("category", "sex", "OnsetRegion", "KingClinicalStage", "Revised_ElEscorial_Criteria"):
        if c in df:
            df[c] = df[c].astype("string").str.strip()

    df = df.rename(columns=ALSFRS_MAP)
    df["gastrostomy"] = df[Q5B].notna() if Q5B in df else False
    df["q5_cutting"] = df[Q5A].fillna(df[Q5B]) if Q5A in df else np.nan
    df["is_als"] = df["category"].eq("ALS")
    df["bulbar_onset"] = df["OnsetRegion"].map({"bulbar": 1.0, "spinal": 0.0})
    df["sex_male"] = df["sex"].map({"M": 1.0, "F": 0.0})

    num_cols = [*ALSFRS_MAP.values(), "q5_cutting", "age", "fvc_pct", "DiagnosticDelay",
                "DiseaseDuration", "alsfrs_r_total_reported", "progression_rate",
                *acoustic_columns(), "Cantagallo_Questionnaire"]
    for c in num_cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if verbose:
        print(f"[voc_als] {xlsx.name}: {df['is_als'].sum()} ALS, {(~df['is_als']).sum()} HC, "
              f"{len(df.columns)} columnes")
    return df


def add_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Targets per al model de veu.

        speech_target   : ítem 1 (1-4) als pacients; 5 als controls (recomanació dels autors)
        dysarthria      : ítem 1 <= 3
        dysphagia       : ítem 3 <= 3 (qualsevol problema de deglució)       <- R1: veu com a senyal de deglució
        diet_change     : ítem 3 <= 2 (canvis de consistència o sonda)
    Als controls sans (sense ALSFRS-R) els assignem funció normal (4). És una SUPOSICIÓ: dir-ho.
    """
    out = df.copy()
    speech = out["q1_speech"].where(out["is_als"], 4)
    swallow = out["q3_swallowing"].where(out["is_als"], 4)
    out["speech_target"] = out["q1_speech"].where(out["is_als"], 5)
    out["dysarthria"] = (speech <= 3).astype(int).where(speech.notna())
    out["dysphagia"] = (swallow <= 3).astype(int).where(swallow.notna())
    out["diet_change"] = (swallow <= 2).astype(int).where(swallow.notna())
    return out


# ---------------------------------------------------------------- àudios
FOLDER_TASK = {**{f"phonation{v}": v.lower() for v in VOWELS},
               **{f"rhythm{s}": s.lower() for s in DDK}}


def index_audio(base: Path = VOC_ALS_DIR) -> pd.DataFrame:
    """Llista dels WAV: subject_id (prefix del nom, p.ex. 'PZ001') i tasca (per la carpeta)."""
    rows = []
    for p in sorted(base.rglob("*.wav")):
        task = FOLDER_TASK.get(p.parent.name)
        if task is None:  # pla B: deduir-la del nom, p.ex. 'PZ001_phonationA'
            task = next((t for f, t in FOLDER_TASK.items() if f.lower() in p.stem.lower()), None)
        rows.append({"subject_id": p.stem.split("_")[0], "task": task, "path": str(p)})
    return pd.DataFrame(rows, columns=["subject_id", "task", "path"])
