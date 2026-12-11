"""Càrrega de VOC-ALS (Dubbioso et al., Scientific Data 2024).

Esperem a data/raw/voc_als/:
    VOC-ALS.xlsx            metadades (una fila per participant)
    <àudios>.wav            una gravació per participant i tasca

Segons el fòrum de Synapse: "HC" = control sa, "ALS" = pacient; l'estadi de
King's només té sentit en pacients. Target recomanat: subescala de parla de
l'ALSFRS-R (1-4) amb els controls sans com a classe 5.

!!! Els noms exactes de columnes i fitxers s'han de VERIFICAR quan tinguem les dades.
    Per això busquem les columnes per paraula clau (find_col).
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .config import VOC_ALS_DIR

TASKS = ["a", "e", "i", "o", "u", "pa", "ta", "ka"]
HEALTHY_CLASS = 5


def find_col(df: pd.DataFrame, *keywords: str) -> str:
    """Primera columna que conté totes les paraules clau (sense distingir majúscules)."""
    for c in df.columns:
        name = str(c).lower()
        if all(k.lower() in name for k in keywords):
            return c
    raise KeyError(f"Cap columna amb {keywords}. Columnes: {list(df.columns)}")


def load_metadata(base: Path = VOC_ALS_DIR) -> pd.DataFrame:
    xlsx = next(iter(sorted(base.glob("*.xlsx"))), None)
    if xlsx is None:
        raise FileNotFoundError(f"No trobo VOC-ALS.xlsx a {base}")
    df = pd.read_excel(xlsx)
    print(f"[voc_als] {xlsx.name}: {df.shape}, columnes: {list(df.columns)}")
    return df


def add_speech_target(df: pd.DataFrame, group_col: str | None = None,
                      speech_col: str | None = None) -> pd.DataFrame:
    """Afegeix `is_als` i `speech_target` (1-4 pacients, 5 controls sans)."""
    out = df.copy()
    group_col = group_col or find_col(out, "categ")  # p.ex. 'Category' amb ALS/HC; ajustar si cal
    out["is_als"] = out[group_col].astype(str).str.upper().str.contains("ALS")
    speech_col = speech_col or find_col(out, "speech")
    out["speech_target"] = pd.to_numeric(out[speech_col], errors="coerce")
    out.loc[~out["is_als"], "speech_target"] = HEALTHY_CLASS
    return out


def index_audio(base: Path = VOC_ALS_DIR) -> pd.DataFrame:
    """Llista dels àudios amb subject_id i tasca deduïts del nom del fitxer.

    Suposa noms tipus 'CT001_phonationA.wav' o 'PZ012_rhythmPA.wav'; ajustar la regex
    `_TASK_RE` si el format real és diferent.
    """
    rows = []
    for p in sorted(base.rglob("*.wav")):
        stem = p.stem
        subject = re.split(r"[_\-\s]", stem)[0]
        task = _parse_task(stem)
        rows.append({"subject_id": subject, "task": task, "path": str(p)})
    return pd.DataFrame(rows, columns=["subject_id", "task", "path"])


_TASK_RE = re.compile(r"(pa|ta|ka|[aeiou])$", re.IGNORECASE)


def _parse_task(stem: str) -> str | None:
    m = _TASK_RE.search(stem)
    return m.group(1).lower() if m else None
