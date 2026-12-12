"""Construcció de l'outcome time-to-gastrostomy i de la censura.

Decisions tancades:
  - temps zero = dia 0 (randomització); horitzó principal 180 dies (365 secundari)
  - gast_time = mínim entre:
      * AE de gastrostomia (Preferred_Term amb gastrostom/feeding tube/peg,
        Start_Date_Delta >= 0 i dins [-30, 3000])
      * primera visita ALSFRS amb Q5b_Cutting_with_Gastrostomy informat i Q5a BUIT (ALSFRS_Delta >= 0).
        5a i 5b són excloents: algun assaig omple totes dues caselles a tothom, i allà el 5b no
        indica gastrostomia
  - gast_prevalent si l'esdeveniment és <= 0 o <= diagnosis_delta
  - censor_time = min(Death_Days, última visita, 730) amb censor_reason
  - es calcula per a TOTS els pacients (`all_subject_ids`), no només els de DEATHDATA: molts
    assajos no hi informen i les seves gastrostomies es perdrien
  - ANTI-LEAKAGE total: Q5b i els AE de gastrostomia només serveixen per a
    l'outcome, mai entren com a features.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZON_PRIMARY_DAYS = 180
HORIZON_SECONDARY_DAYS = 365
ADMIN_CENSOR_DAYS = 730
AE_WINDOW = (-30, 3000)


def all_subject_ids(tables: dict[str, pd.DataFrame]) -> pd.Index:
    """Tots els pacients amb dades basals, de mort o alguna visita clínica."""
    sources = ("DEMOGRAPHICS", "ALSHISTORY", "DEATHDATA", "ALSFRS", "FVC", "SVC", "VITALSIGNS")
    ids = pd.concat([tables[t]["subject_id"] for t in sources])
    return pd.Index(np.sort(ids.astype("int64").unique()), name="subject_id")


def gastrostomy_events(ae: pd.DataFrame) -> pd.DataFrame:
    """AE rellevants (gastrostomia) amb start_date_delta dins la finestra."""
    g = ae[ae["is_gastrostomy"]].copy()
    g = g[g["delta_days"].between(*AE_WINDOW)]
    return g[["subject_id", "delta_days", "preferred_term", "lowest_level_term", "severity", "outcome"]]


def build_outcome(alsfrs: pd.DataFrame, events: pd.DataFrame,
                  history: pd.DataFrame, death: pd.DataFrame,
                  visit_sources: list[pd.DataFrame], subject_ids: pd.Index) -> pd.DataFrame:
    """Taula d'outcome: una fila per cada pacient de `subject_ids`."""
    # 1) gastrostomia via Q5b informat, sense Q5a, a una visita ALSFRS (delta >= 0)
    q5b = alsfrs[alsfrs["q5b"].notna() & alsfrs["q5a"].isna() & (alsfrs["delta_days"] >= 0)]
    gast_alsfrs = q5b.groupby("subject_id")["delta_days"].min().rename("gast_time_alsfrs")

    # 2) gastrostomia via AE (finestra [-30, 3000])
    gast_ae = events.groupby("subject_id")["delta_days"].min().rename("gast_time_ae")

    # última visita clínica (font: ALSFRS, FVC, SVC, VITALSIGNS)
    last = None
    for src in visit_sources:
        m = src.groupby("subject_id")["delta_days"].max()
        last = m if last is None else pd.concat([last, m]).groupby(level=0).max()
    last = last.rename("last_visit_days")

    out = pd.concat([gast_alsfrs, gast_ae, last], axis=1)
    out = out.reindex(pd.Index(subject_ids, name="subject_id")).reset_index()

    out["gast_time"] = out[["gast_time_alsfrs", "gast_time_ae"]].min(axis=1)
    out["gast_event"] = out["gast_time"].notna().astype(int)
    out["gast_source"] = np.select(
        [out["gast_time_alsfrs"].notna() & out["gast_time_ae"].notna(),
         out["gast_time_alsfrs"].notna(), out["gast_time_ae"].notna()],
        ["both", "alsfrs_q5b", "adverse_event"], default="")

    hist = history.set_index("subject_id")
    out = out.merge(hist[["diagnosis_delta"]], left_on="subject_id", right_index=True, how="left")
    out["gast_prevalent"] = (
        out["gast_event"].eq(1) & (out["gast_time"] <= 0) | (out["gast_event"].eq(1) & (out["gast_time"] <= out["diagnosis_delta"]))
    ).astype(int)

    d = death.set_index("subject_id")
    out = out.merge(d[["died", "death_days"]], left_on="subject_id", right_index=True, how="left")
    out["died"] = out["died"].eq(True)                          # sense registre de mort -> False

    # censura: min(mort, última visita, 730)
    cand = pd.concat([out["death_days"], out["last_visit_days"],
                      pd.Series(ADMIN_CENSOR_DAYS, index=out.index)], axis=1)
    out["censor_time"] = cand.min(axis=1)
    reasons = np.select(
        [out["death_days"].notna() & (out["death_days"] == out["censor_time"]),
         out["last_visit_days"].notna() & (out["last_visit_days"] == out["censor_time"])],
        ["death", "last_visit"], default="admin_730")
    out["censor_reason"] = reasons
    # Sense cap visita ni data de mort no hi ha seguiment: no és una censura administrativa
    no_followup = out["death_days"].isna() & out["last_visit_days"].isna()
    out.loc[no_followup, "censor_time"] = np.nan
    out.loc[no_followup, "censor_reason"] = "no_followup"
    # temps d'anàlisi de supervivència
    out["time_days"] = np.minimum(out["gast_time"].fillna(np.inf), out["censor_time"]).replace(np.inf, np.nan)
    out["time_months"] = out["time_days"] / 30.44

    keep = ["subject_id", "gast_time", "gast_event", "gast_prevalent", "gast_source",
            "censor_time", "censor_reason", "died", "death_days", "last_visit_days",
            "time_days", "time_months"]
    return out[keep]
