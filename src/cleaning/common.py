"""Utilitats comunes: lectura de CSV, snake_case, claus i deltes de temps."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

DAYS_PER_MONTH = 30.44
# Finestra de validesa dels deltes (dies respecte al dia 0 = randomització)
DELTA_MIN, DELTA_MAX = -730, 3100

_SNAKE_RE = re.compile(r"[^0-9a-zA-Z]+")


def snake(name: str) -> str:
    """Normalitza un nom de columna a snake_case."""
    s = _SNAKE_RE.sub("_", str(name).strip().lstrip("﻿")).strip("_").lower()
    return re.sub(r"_+", "_", s)


def read_csv(path: Path) -> pd.DataFrame:
    """Llegeix un CSV de PRO-ACT (amb BOM) i normalitza les columnes a snake_case."""
    df = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    df.columns = [snake(c) for c in df.columns]
    return df


def clean_subject_id(df: pd.DataFrame, col: str = "subject_id") -> pd.DataFrame:
    """subject_id sempre enter i vàlid; les files amb id no vàlid es descarten (es compten)."""
    df = df.copy()
    before = len(df)
    df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[df[col].notna()]
    df[col] = df[col].astype(np.int64)
    df.attrs["dropped_bad_subject_id"] = before - len(df)
    return df.reset_index(drop=True)


def num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def add_delta(df: pd.DataFrame, days_col: str) -> pd.DataFrame:
    """Afegeix delta_days (int, mai es perd) i delta_months = delta_days / 30.44."""
    df = df.copy()
    df["delta_days"] = num(df[days_col])
    df = df[df["delta_days"].notna()].copy()
    df["delta_days"] = df["delta_days"].astype(np.int64)
    df["delta_months"] = df["delta_days"] / DAYS_PER_MONTH
    return df.drop(columns=[days_col])


def clamp_delta(df: pd.DataFrame) -> pd.DataFrame:
    """Descarta files amb delta fora de [DELTA_MIN, DELTA_MAX] (massa allunyades del dia 0)."""
    return df[df["delta_days"].between(DELTA_MIN, DELTA_MAX)].reset_index(drop=True)


def bool_col(s: pd.Series) -> pd.Series:
    """Sí/No -> bool (altres valors -> NA)."""
    return s.astype(str).str.strip().str.lower().map({"yes": True, "no": False, "1": True, "0": False, "true": True, "false": False})
