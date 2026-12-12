"""De visites a una taula per pacient: característiques a la visita de referència + temps de les fites.

Fites (definicions OFICIALS del repte R1, en mesos des de l'inici de símptomes):
    peg   : primera visita amb ítem 3 <= 1 (alimentació per sonda) o ítem 5b (gastrostomia)
    niv   : primera visita amb ítem 12 <= 3 (ús de BiPAP; 0 = ventilació invasiva)
    death : data de mort (DeathData)
Com que PEG i VNI es detecten a les visites, el temps real és entre la visita
anterior i aquesta (censura per interval): ho tractem com el temps de la visita.

FUITES: els ítems que DEFINEIXEN una fita no poden ser predictors d'aquesta fita
(xerrada del Dr. Caravaca: "predir la gastrostomia amb l'ítem 5b, o la VNI amb l'ítem 12").
Per això cada fita té el seu conjunt de característiques (`features_for`): per a la PEG
traiem els ítems 3 i 5 de les subescales, del total i del ΔFS; per a la VNI, l'ítem 12.
L'ítem 5 hi és perquè la pregunta canvia amb la gastrostomia (5a -> 5b): a les dades netejades
és NaN precisament quan ja n'hi ha, i aquest buit delataria la PEG.
Els estadis King's/MiToS fan servir aquests ítems -> només per a la mort.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .alsfrs import ITEMS, SUBSCORES, delta_fs
from .staging import add_stages

BASE_FEATURES = [
    "age", "sex_male", "bulbar_onset",
    "months_from_onset", "diagnostic_delay_months",
    "alsfrs_r_total", *[f"{k}_subscore" for k in SUBSCORES],
    "delta_fs", "kings_stage_num", "mitos_stage",
]

EVENTS = ("peg", "niv", "death")

# PEG i VNI només s'observen a les visites; la mort, pel registre. Si algú mor molt després de
# l'última visita, no sabem si entremig va tenir PEG/VNI. Només considerem la mort com a
# desenllaç "conegut" per a PEG/VNI si passa com a molt GRACE_MONTHS després de l'última visita.
GRACE_MONTHS = 3.0

# Ítems que defineixen cada fita (no es poden fer servir com a predictors d'aquesta fita)
EVENT_ITEMS = {"peg": "q3_swallowing", "niv": "q12_resp_insufficiency"}

# Sense diagnostic_delay_months (només és als models de mort): amb PRO-ACT no aporta res per a PEG/VNI
# (HR ~1,00) i el fet que falti depèn de l'assaig, que també determina com es registra la gastrostomia.
_COMMON = ["age", "sex_male", "bulbar_onset", "months_from_onset"]
EVENT_FEATURES = {
    "peg": [*_COMMON, "alsfrs_wo_peg", "q1_speech", "q2_salivation", "bulbar_wo_peg",
            "fine_motor_wo_q5", "gross_motor_subscore", "respiratory_subscore", "delta_fs_wo_peg"],
    "niv": [*_COMMON, "alsfrs_wo_niv", "bulbar_subscore", "fine_motor_subscore",
            "gross_motor_subscore", "q10_dyspnea", "q11_orthopnea", "resp_wo_niv", "delta_fs_wo_niv"],
    "death": BASE_FEATURES,
    # "Què arriba primer?" (PEG / VNI / mort): sense els ítems 3, 5 NI 12
    "first": [*_COMMON, "alsfrs_wo_both", "q1_speech", "q2_salivation", "fine_motor_wo_q5",
              "gross_motor_subscore", "q10_dyspnea", "q11_orthopnea", "delta_fs_wo_both"],
}

# Variables opcionals: s'usen automàticament si el loader les aporta (prioritat 3: pes i FVC)
OPTIONAL_FEATURES = ["fvc_pct", "weight_change_pct", "bmi"]

# Puntuacions de les quals calculem història (pendent des de la 1a visita i canvi recent)
HISTORY_SCORES = {
    "peg": ["alsfrs_wo_peg", "bulbar_wo_peg", "fvc_pct", "weight_change_pct"],
    "niv": ["alsfrs_wo_niv", "resp_wo_niv", "fvc_pct"],
    "death": ["alsfrs_r_total", "bulbar_subscore", "respiratory_subscore", "fvc_pct"],
    "first": ["alsfrs_wo_both", "bulbar_wo_peg", "resp_wo_niv", "fvc_pct", "weight_change_pct"],
}
# (fvc_pct i weight_change_pct només entren si el carregador les aporta)
MEASURE_DAYS_COL = {"fvc_pct": "fvc_pct_days", "weight_change_pct": "weight_kg_days"}


def features_for(event: str, dynamic: bool = False) -> list[str]:
    """Característiques per a una fita. Amb dynamic=True hi afegeix la història fins a la visita."""
    feats = list(EVENT_FEATURES[event]) + OPTIONAL_FEATURES
    if dynamic:
        feats += ["visit_idx", "months_since_first_visit"]
        for c in HISTORY_SCORES[event]:
            feats += [f"{c}_slope", f"{c}_recent"]
    return feats


def peg_condition(v: pd.DataFrame) -> pd.Series:
    """Ítem 3 <= 1 (sonda) o gastrostomia confirmada per l'ítem 5b."""
    return (v["q3_swallowing"] <= 1) | v["gastrostomy"].fillna(False).astype(bool)


def niv_condition(v: pd.DataFrame) -> pd.Series:
    return v["q12_resp_insufficiency"] <= 3


def prepare_visits(visits: pd.DataFrame) -> pd.DataFrame:
    """Afegeix estadis i variables derivades a la taula de visites de `proact.build_visits`."""
    v = add_stages(visits)
    v["delta_fs"] = delta_fs(v["alsfrs_r_total"], v["months_from_onset"])
    v["mitos_stage"] = pd.to_numeric(v["mitos_stage"], errors="coerce").astype(float)
    site = v.get("site_of_onset", pd.Series("", index=v.index)).astype(str).str.lower()
    v["bulbar_onset"] = site.str.contains("bulb").astype(float).where(site.ne("nan") & site.ne(""))
    sex = v.get("sex", pd.Series(np.nan, index=v.index)).astype(str).str.lower()
    v["sex_male"] = sex.str.startswith("m").astype(float).where(sex.isin(["male", "female", "m", "f"]))
    if {"diagnosis_days", "onset_days"} <= set(v.columns):
        v["diagnostic_delay_months"] = (v["diagnosis_days"] - v["onset_days"]) / 30.44
    else:
        v["diagnostic_delay_months"] = np.nan

    # Versions sense els ítems que defineixen cada fita (PEG: 3 i 5; VNI: 12). Se sumen els ítems,
    # en lloc de restar del total, perquè un q5 buit no es propagui a les variables de la PEG.
    def total_without(*items: str) -> pd.Series:
        cols = [c for c in ITEMS if c not in items]
        return v[cols].sum(axis=1, min_count=len(cols))

    m = v["months_from_onset"]
    v["fine_motor_wo_q5"] = v["q4_handwriting"] + v["q6_dressing"]
    v["bulbar_wo_peg"] = v["q1_speech"] + v["q2_salivation"]
    v["alsfrs_wo_peg"] = total_without("q3_swallowing", "q5_cutting")
    v["delta_fs_wo_peg"] = ((40 - v["alsfrs_wo_peg"]) / m).where(m > 0)
    v["resp_wo_niv"] = v["q10_dyspnea"] + v["q11_orthopnea"]
    v["alsfrs_wo_niv"] = v["alsfrs_r_total"] - v["q12_resp_insufficiency"]
    v["delta_fs_wo_niv"] = ((44 - v["alsfrs_wo_niv"]) / m).where(m > 0)
    v["alsfrs_wo_both"] = total_without("q3_swallowing", "q5_cutting", "q12_resp_insufficiency")
    v["delta_fs_wo_both"] = ((36 - v["alsfrs_wo_both"]) / m).where(m > 0)
    return add_history(v)


def add_history(v: pd.DataFrame, id_col: str = "subject_id") -> pd.DataFrame:
    """Variables d'història a cada visita, fent servir NOMÉS visites anteriors o la mateixa.

        visit_idx                 : nº de visita (0 = primera)
        months_since_first_visit
        <score>_slope             : (valor ara - valor 1a visita) / mesos entre elles
        <score>_recent            : (valor ara - valor visita anterior) / mesos entre elles
    """
    t = "months_from_onset"
    v = v.sort_values([id_col, t]).copy()
    g = v.groupby(id_col, sort=False)
    v["visit_idx"] = g.cumcount()
    v["months_since_first_visit"] = v[t] - g[t].transform("first")
    scores = sorted({c for cs in HISTORY_SCORES.values() for c in cs if c in v.columns})
    ids = v[id_col]
    for c in scores:
        # Primer valor i valor anterior NO nuls (FVC i pes poden faltar en algunes visites)
        t_obs = v[t].where(v[c].notna())
        # FVC i pes s'arrosseguen de la mesura anterior: fem servir el moment real de la mesura
        meas_days = MEASURE_DAYS_COL.get(c)
        if meas_days in v.columns and "days" in v.columns:
            t_obs = t_obs - (v["days"] - v[meas_days]) / 30.44
        first, t_first = v[c].groupby(ids).transform("first"), t_obs.groupby(ids).transform("first")
        prev = v[c].groupby(ids).transform(lambda x: x.ffill().shift())
        t_prev = t_obs.groupby(ids).transform(lambda x: x.ffill().shift())
        dt, dt_prev = t_obs - t_first, t_obs - t_prev
        v[f"{c}_slope"] = ((v[c] - first) / dt).where(dt > 0)
        v[f"{c}_recent"] = ((v[c] - prev) / dt_prev).where(dt_prev > 0)
    return v


def event_times(v: pd.DataFrame, id_col: str = "subject_id") -> pd.DataFrame:
    """Temps (mesos des de l'inici) de cada fita per pacient; NaN si no s'ha observat."""
    t = "months_from_onset"
    def first(cond: pd.Series) -> pd.Series:
        return v.loc[cond.fillna(False).astype(bool)].groupby(id_col)[t].min()

    out = pd.DataFrame(index=pd.Index(v[id_col].unique(), name=id_col))
    out["peg"] = first(peg_condition(v))
    out["niv"] = first(niv_condition(v))
    if "died" in v and "death_months_from_onset" in v:
        d = v.groupby(id_col).agg(died=("died", "max"), dm=("death_months_from_onset", "min"))
        died = d["died"].map(lambda x: x is True or x == 1).astype(bool)
        out["death"] = d["dm"].where(died)
    else:
        out["death"] = np.nan
    out["last_visit"] = v.groupby(id_col)[t].max()
    # Gastrostomia amb data coneguda (esdeveniment advers) després de l'última visita: cap visita la
    # mostra. La comptem amb el mateix marge que la mort; més enllà ja no hi ha seguiment.
    # Només si la definició de PEG vigent inclou la gastrostomia (validation.py en prova d'altres).
    counts = bool(peg_condition(pd.DataFrame({"q3_swallowing": [4.0], "gastrostomy": [True]})).iloc[0])
    if counts and "gastrostomy_months_from_onset" in v:
        g = v.groupby(id_col)["gastrostomy_months_from_onset"].first()
        out["peg"] = out["peg"].fillna(g.where(g <= out["last_visit"] + GRACE_MONTHS))
    return out


def reference_visit(v: pd.DataFrame, id_col: str = "subject_id", time_col: str = "months_from_onset",
                    which: str = "first") -> pd.DataFrame:
    """La primera (o l'última) visita SENCERA de cada pacient, amb els seus NaN.

    No fem servir groupby().first(): agafa el primer valor no nul de cada columna i, si a la
    primera visita falta l'FVC o el pes, l'ompliria amb el d'una visita posterior (fuita del futur).
    """
    v = v.sort_values([id_col, time_col], kind="stable")
    return v.drop_duplicates(id_col, keep=which).set_index(id_col)


def landmark_table(v: pd.DataFrame, features: list[str] = BASE_FEATURES,
                   id_col: str = "subject_id") -> pd.DataFrame:
    """Una fila per pacient amb les característiques a la PRIMERA visita (landmark)."""
    first = reference_visit(v, id_col)
    cols = [c for c in features if c in first.columns]
    return first[cols]


def survival_frame(v: pd.DataFrame, event: str = "death", id_col: str = "subject_id",
                   features: list[str] | None = None) -> pd.DataFrame:
    """Temps des de la primera visita fins a la fita (o censura) + característiques basals.

    Censura: última visita, o data de mort per a PEG/VNI (risc competitiu simplificat).
    Exclou pacients que ja tenien la fita a la primera visita.
    """
    X = landmark_table(v, features if features is not None else features_for(event))
    ev = event_times(v, id_col)
    t0 = v.groupby(id_col)["months_from_onset"].min()
    te = ev[event]
    censor = ev["last_visit"]
    if event != "death":
        censor = pd.concat([censor, ev["death"]], axis=1).min(axis=1)
    observed = te.notna()
    duration = te.where(observed, censor) - t0
    df = X.assign(duration=duration, event=observed.astype(int))
    df = df[~(observed & (te <= t0))]           # ja la tenia a l'inici
    return df[df["duration"] > 0].reset_index()
