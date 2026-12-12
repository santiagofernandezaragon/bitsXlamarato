"""Validacions automàtiques que fallen LOUDLY (SystemExit amb missatge clar)."""
from __future__ import annotations

import numpy as np
import pandas as pd

# Rangos exigits
RANGE_CHECKS = [
    ("subjects", "age", 18, 100),
    ("visits", "alsfrs_r_total", 0, 48),
    ("visits", "fvc_pct", 0, 120),      # 0 ja s'ha posat NA; ací (0,120]
    ("visits", "svc_pct", 0, 120),
    ("visits", "weight_kg", 30, 250),
]
Q_COLS = ["q1", "q2", "q3", "q4", "q5a", "q6", "q7", "q8", "q9", "q10", "r_1", "r_2", "r_3"]

# Cobertura mínima exigida (> 50%) sobre les features clau
KEY_COVERAGE = ["q3", "fvc_pct", "weight_kg", "age", "site_of_onset"]
MIN_KEY_COVERAGE = 0.50

# Esdeveniments esperats (~2000 events, ~400 prevalents)
EXPECTED_EVENTS = (800, 4000)
EXPECTED_PREVALENT = (100, 1000)

DELTA_MIN, DELTA_MAX = -730, 3100


def _fail(msg: str):
    raise SystemExit(f"\n❌ VALIDACIÓ FALLIDA: {msg}\n")


def validate(data: dict[str, pd.DataFrame]) -> dict:
    subjects, visits, feats, labs = data["subjects"], data["visits"], data["features"], data["labs_long"]
    stats = {}

    # 1) subject_id vàlid sempre
    for name, df in [("subjects", subjects), ("visits", visits), ("features", feats), ("labs_long", labs)]:
        if df["subject_id"].isna().any() or not np.issubdtype(df["subject_id"].dtype, np.integer):
            _fail(f"{name}: hi ha subject_id no vàlids")

    # 2) no duplicats
    if visits.duplicated(["subject_id", "delta_days"]).any():
        _fail("visits_long té duplicats (subject_id, delta_days)")
    if labs.duplicated(["subject_id", "delta_days", "analyte"]).any():
        _fail("labs_long té duplicats (subject_id, delta_days, analyte)")
    if subjects.duplicated(["subject_id"]).any():
        _fail("subjects té subject_id duplicats")

    # 3) rangs
    for table, col, lo, hi in RANGE_CHECKS:
        df = {"subjects": subjects, "visits": visits}[table]
        v = df[col].dropna()
        if table == "visits" and col in ("fvc_pct", "svc_pct"):
            bad = v[(v <= lo) | (v > hi)]
        else:
            bad = v[(v < lo) | (v > hi)]
        if len(bad):
            _fail(f"{table}.{col}: {len(bad)} valors fora de [{lo},{hi}] (ex: {bad.iloc[0]})")
    for q in Q_COLS:
        v = visits[q].dropna()
        if len(v[(v < 0) | (v > 4)]):
            _fail(f"visits.{q}: valors fora de [0,4]")

    # 4) deltes dins [-730, 3100]
    for name, df in [("visits", visits), ("labs_long", labs)]:
        v = df["delta_days"]
        if len(v[(v < DELTA_MIN) | (v > DELTA_MAX)]):
            _fail(f"{name}: hi ha deltes fora de [{DELTA_MIN},{DELTA_MAX}]")

    # 5) cobertura > 50% en features clau, mesurada sobre la població d'anàlisi:
    #    subjectes amb almenys una visita ALSFRS (base del predictor)
    alsfrs_subjects = data["tables"]["ALSFRS"]["subject_id"].unique()
    n = len(alsfrs_subjects)
    sub = subjects[subjects["subject_id"].isin(alsfrs_subjects)]
    vis = visits[visits["subject_id"].isin(alsfrs_subjects)]
    cov = {}
    for c in ["age", "site_of_onset"]:
        cov[c] = sub[c].notna().sum() / n
    stats["site_source"] = sub["site_of_onset_source"].fillna("falta").value_counts().to_dict()
    for c in ["q3", "fvc_pct", "weight_kg"]:
        cov[c] = vis.groupby("subject_id")[c].apply(lambda s: s.notna().any()).sum() / n
    stats["coverage"] = cov
    for c, v in cov.items():
        if v <= MIN_KEY_COVERAGE:
            _fail(f"cobertura de '{c}' = {v:.1%} (mínim {MIN_KEY_COVERAGE:.0%})")

    # 6) distribució de l'outcome (~2000 events, ~400 prevalents)
    ev = int(subjects["gast_event"].sum())
    prev = int(subjects["gast_prevalent"].sum())
    stats["events"] = ev
    stats["prevalent"] = prev
    stats["n_subjects"] = n
    if not (EXPECTED_EVENTS[0] <= ev <= EXPECTED_EVENTS[1]):
        _fail(f"gast_event = {ev}, esperàvem ~{EXPECTED_EVENTS} events")
    if not (EXPECTED_PREVALENT[0] <= prev <= EXPECTED_PREVALENT[1]):
        _fail(f"gast_prevalent = {prev}, esperàvem ~{EXPECTED_PREVALENT} prevalents")

    # 6b) desenllaç calculat per a tothom (no només els pacients de DEATHDATA)
    if subjects["gast_event"].isna().any() or not set(visits["subject_id"]) <= set(subjects["subject_id"]):
        _fail("hi ha pacients sense desenllaç calculat (gast_event buit o absents de subjects)")

    # 6c) cap mesura posterior a la visita
    for c in ("fvc_pct_days", "weight_kg_days"):
        n_future = int((visits[c] > visits["delta_days"]).sum())
        if n_future:
            _fail(f"visits_long.{c}: {n_future} mesures posteriors a la visita")

    # 7) anti-leakage: cap columna de gastrostomia a features/visites
    leak = [c for c in list(feats.columns) + list(visits.columns)
            if "gast" in c.lower() or "q5b" in c.lower()]
    if leak:
        _fail(f"FUITA: columnes de gastrostomia a les features: {leak}")

    return stats
