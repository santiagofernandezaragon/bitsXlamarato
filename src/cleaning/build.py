"""Muntatge de les taules de sortida a partir dels parsers.

Sortides (a data/processed/):
  subjects.csv        una fila per subjecte (demografia, onset, escorial, riluzole,
                      mort i outcome gastrostomia + censura)
  visits_long.csv     una fila per (subjecte, visita) amb totes les mesures en columnes;
                      ALSFRS només el mateix dia; la resta de mesures, l'última ANTERIOR
                      o del mateix dia (com a molt 92 dies abans), mai una de posterior
  features_subject.csv  per subjecte: baseline (valor a delta més proper a 0), últim
                      valor, slope per mes, mínim, màxim, nombre de visites
  labs_long.csv       laboratori en format llarg normalitzat
  events.csv          esdeveniments adversos rellevants (gastrostomia)
  neurofilament_long.csv / muscle_long.csv   opcionals
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

MEASURE_TOLERANCE_DAYS = 92   # el mateix límit que ela.proact.MEASURE_TOLERANCE_DAYS
MIN_LAB_COVERAGE = 0.30   # cobertura >= 30% dels subjectes per entrar al wide

# Dia real de la mesura: per auditar que no és posterior a la visita. No són mesures.
MEASURE_DAY_COLS = ["fvc_pct_days", "weight_kg_days"]

MEASURE_COLS = [
    "alsfrs_r_total", "q1", "q2", "q3", "q4", "q5a", "q6", "q7", "q8", "q9", "q10",
    "r_1", "r_2", "r_3", "bulbar_subscore", "fine_motor_subscore",
    "gross_motor_subscore", "respiratory_subscore",
    "fvc_pct", "svc_pct", "weight_kg", "height_cm", "bmi", "pulse",
    "respiratory_rate", "bp_systolic", "bp_diastolic",
]


def _attach_previous(grid: pd.DataFrame, src: pd.DataFrame, col: str,
                     tolerance: int | None = MEASURE_TOLERANCE_DAYS, keep_day: bool = False) -> pd.DataFrame:
    """Afegeix a cada visita l'últim valor no nul de `col` ANTERIOR o del mateix dia (mai posterior).

    tolerance: antiguitat màxima en dies (None = sense límit).
    keep_day : afegeix `<col>_days`, el dia real de la mesura.
    """
    s = src[["subject_id", "delta_days", col]].dropna()
    s = s.astype({"subject_id": "int64", "delta_days": "int64"}).sort_values("delta_days", kind="stable")
    if keep_day:
        s[f"{col}_days"] = s["delta_days"]
    return pd.merge_asof(grid.sort_values("delta_days", kind="stable"), s, on="delta_days", by="subject_id",
                         direction="backward", tolerance=tolerance)


def build_subjects(tables: dict[str, pd.DataFrame], outcome: pd.DataFrame) -> pd.DataFrame:
    demo = tables["DEMOGRAPHICS"]
    subj = outcome[["subject_id"]].copy()        # tots els pacients, també els que no tenen demografia
    for name, cols in [
        ("ALSHISTORY", ["site_of_onset", "site_of_onset_source", "onset_delta", "diagnosis_delta",
                        "delay_diagnosis_days", "disease_duration"]),
        ("ELESCORIAL", ["el_escorial"]),
        ("FAMILYHISTORY", ["family_hx_als_mutation", "family_hx_neuro_disease"]),
        ("RILUZOLE", ["used_riluzole"]),
        ("TREATMENT", ["study_arm"]),
    ]:
        subj = subj.merge(tables[name][["subject_id"] + cols], on="subject_id", how="left")
    subj = subj.merge(demo, on="subject_id", how="left")
    subj = subj.merge(outcome, on="subject_id", how="left")
    # categoria explícita per als que falten (els models fan servir site_of_onset i n'imputen els buits)
    subj["site_of_onset_filled"] = subj["site_of_onset"].fillna("Unknown")
    return subj.sort_values("subject_id").reset_index(drop=True)


def build_visits_long(tables: dict[str, pd.DataFrame], subjects: pd.DataFrame) -> pd.DataFrame:
    als, fvc, svc, vs, labs = (tables["ALSFRS"], tables["FVC"], tables["SVC"],
                               tables["VITALSIGNS"], tables["LABS"])
    # graella de visites = unió dels deltes de les fonts clíniques
    grid = pd.concat([als[["subject_id", "delta_days"]], fvc[["subject_id", "delta_days"]],
                      svc[["subject_id", "delta_days"]], vs[["subject_id", "delta_days"]]]
                     ).drop_duplicates().reset_index(drop=True)
    grid["delta_months"] = grid["delta_days"] / 30.44

    hist = subjects.set_index("subject_id")
    grid["time_since_onset"] = grid["delta_days"] - grid["subject_id"].map(hist["onset_delta"])
    grid["time_since_diagnosis"] = grid["delta_days"] - grid["subject_id"].map(hist["diagnosis_delta"])

    # ALSFRS (sense q5b: anti-leakage, només serveix per a l'outcome)
    als_cols = ["q1", "q2", "q3", "q4", "q5a", "q6", "q7", "q8", "q9", "q10",
                "r_1", "r_2", "r_3", "alsfrs_r_total"]
    # Només el mateix dia: un qüestionari no s'ha de repetir ni avançar a visites d'altres fonts
    v = grid.merge(als[["subject_id", "delta_days", *als_cols]].drop_duplicates(
        ["subject_id", "delta_days"], keep="last"), on=["subject_id", "delta_days"], how="left")

    def subscore(df, cols):
        return df[cols].sum(axis=1, min_count=len(cols))

    v["bulbar_subscore"] = subscore(v, ["q1", "q2", "q3"])
    v["fine_motor_subscore"] = subscore(v, ["q4", "q5a", "q6"])
    v["gross_motor_subscore"] = subscore(v, ["q7", "q8", "q9"])
    v["respiratory_subscore"] = subscore(v, ["r_1", "r_2", "r_3"])

    v = _attach_previous(v, fvc, "fvc_pct", keep_day=True)
    v = _attach_previous(v, svc, "svc_pct", keep_day=True)
    # fallback clínic: quan manca FVC s'usa SVC (pràctica habitual en ELA bulbar)
    v["fvc_pct"] = v["fvc_pct"].fillna(v["svc_pct"])
    v["fvc_pct_days"] = v["fvc_pct_days"].fillna(v["svc_pct_days"])
    v = v.drop(columns="svc_pct_days")
    v = _attach_previous(v, vs, "weight_kg", keep_day=True)
    v = _attach_previous(v, vs, "height_cm", tolerance=None)     # constant en adults i sovint només basal
    v["bmi"] = v["weight_kg"] / (v["height_cm"] / 100) ** 2
    for c in ("pulse", "respiratory_rate", "bp_systolic", "bp_diastolic"):
        v = _attach_previous(v, vs, c)

    # LABS: wide subjecte x delta x analít (només analits amb cobertura >= 30%)
    lab = labs.dropna(subset=["value"])
    n_subjects = subjects["subject_id"].nunique()
    cov = lab.groupby("analyte")["subject_id"].nunique() / n_subjects
    keep_analytes = cov[cov >= MIN_LAB_COVERAGE].index.tolist()
    lab = lab[lab["analyte"].isin(keep_analytes)]
    lab_wide = (lab.groupby(["subject_id", "delta_days", "analyte"])["value"].mean()
                .reset_index()
                .pivot(index=["subject_id", "delta_days"], columns="analyte", values="value")
                .reset_index())
    for a in keep_analytes:
        v = _attach_previous(v, lab_wide, a)

    return v.sort_values(["subject_id", "delta_days"]).reset_index(drop=True), keep_analytes


def build_features_subject(visits: pd.DataFrame) -> pd.DataFrame:
    """Per subjecte: baseline (valor no nul més proper al dia 0), últim, slope/mes, min, max, n_visites."""
    meas = [c for c in MEASURE_COLS if c in visits.columns]
    lab_cols = [c for c in visits.columns if c not in
                {"subject_id", "delta_days", "delta_months", "time_since_onset", "time_since_diagnosis",
                 *MEASURE_DAY_COLS, *meas}]
    all_meas = meas + lab_cols

    rows = []
    for sid, g in visits.groupby("subject_id"):
        g = g.sort_values("delta_days")
        row = {"subject_id": sid,
               "n_visits": len(g),
               "first_visit_days": g["delta_days"].min(),
               "last_visit_days": g["delta_days"].max()}
        for c in all_meas:
            s = g[c]
            obs = s.dropna()                     # hi ha visites sense ALSFRS, sense FVC...
            row[f"{c}_baseline"] = obs.loc[g.loc[obs.index, "delta_days"].abs().idxmin()] if len(obs) else np.nan
            row[f"{c}_last"] = obs.iloc[-1] if len(obs) else np.nan
            row[f"{c}_min"] = s.min()
            row[f"{c}_max"] = s.max()
            x, y = g["delta_months"].to_numpy(), s.to_numpy(dtype=float)
            m = ~np.isnan(y)
            if m.sum() >= 2 and np.ptp(x[m]) > 0:
                row[f"{c}_slope_per_month"] = np.polyfit(x[m], y[m], 1)[0]
            else:
                row[f"{c}_slope_per_month"] = np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def write_all(out_dir: Path, tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    from .outcome import all_subject_ids, build_outcome, gastrostomy_events

    out_dir.mkdir(parents=True, exist_ok=True)
    outcome = build_outcome(tables["ALSFRS"], gastrostomy_events(tables["ADVERSEEVENTS"]),
                           tables["ALSHISTORY"], tables["DEATHDATA"],
                           [tables["ALSFRS"], tables["FVC"], tables["SVC"], tables["VITALSIGNS"]],
                           all_subject_ids(tables))
    subjects = build_subjects(tables, outcome)
    visits, keep_analytes = build_visits_long(tables, subjects)
    feats = build_features_subject(visits)
    labs_long = tables["LABS"].dropna(subset=["value"])
    labs_long = labs_long[labs_long["analyte"].isin(keep_analytes)]
    # alguns analits arriben per més d'un test_name al mateix delta -> mitjana
    labs_long = (labs_long.groupby(["subject_id", "delta_days", "delta_months", "analyte", "unit_std"], as_index=False)["value"]
                 .mean())
    events = gastrostomy_events(tables["ADVERSEEVENTS"])

    subjects.to_csv(out_dir / "subjects.csv", index=False)
    visits.to_csv(out_dir / "visits_long.csv", index=False)
    feats.to_csv(out_dir / "features_subject.csv", index=False)
    labs_long.to_csv(out_dir / "labs_long.csv", index=False)
    events.to_csv(out_dir / "events.csv", index=False)
    tables["NEUROFILAMENT"].to_csv(out_dir / "neurofilament_long.csv", index=False)
    pd.concat([tables["MUSCLESTRENGTH"], tables["HANDGRIPSTRENGTH"]]).to_csv(
        out_dir / "muscle_long.csv", index=False)

    return {"subjects": subjects, "visits": visits, "features": feats,
            "labs_long": labs_long, "events": events,
            "kept_analytes": keep_analytes, "tables": tables}
