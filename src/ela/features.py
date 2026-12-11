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
traiem l'ítem 3 de la subescala bulbar, del total i del ΔFS; per a la VNI, l'ítem 12.
Els estadis King's/MiToS fan servir aquests ítems -> només per a la mort.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .alsfrs import SUBSCORES, delta_fs
from .staging import add_stages

BASE_FEATURES = [
    "age", "sex_male", "bulbar_onset",
    "months_from_onset", "diagnostic_delay_months",
    "alsfrs_r_total", *[f"{k}_subscore" for k in SUBSCORES],
    "delta_fs", "kings_stage_num", "mitos_stage",
]

EVENTS = ("peg", "niv", "death")

# Ítems que defineixen cada fita (no es poden fer servir com a predictors d'aquesta fita)
EVENT_ITEMS = {"peg": "q3_swallowing", "niv": "q12_resp_insufficiency"}

_COMMON = ["age", "sex_male", "bulbar_onset", "months_from_onset", "diagnostic_delay_months"]
EVENT_FEATURES = {
    "peg": [*_COMMON, "alsfrs_wo_peg", "q1_speech", "q2_salivation", "bulbar_wo_peg",
            "fine_motor_subscore", "gross_motor_subscore", "respiratory_subscore", "delta_fs_wo_peg"],
    "niv": [*_COMMON, "alsfrs_wo_niv", "bulbar_subscore", "fine_motor_subscore",
            "gross_motor_subscore", "q10_dyspnea", "q11_orthopnea", "resp_wo_niv", "delta_fs_wo_niv"],
    "death": BASE_FEATURES,
}


def features_for(event: str) -> list[str]:
    return list(EVENT_FEATURES[event])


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

    # Versions sense els ítems que defineixen cada fita
    m = v["months_from_onset"]
    v["bulbar_wo_peg"] = v["q1_speech"] + v["q2_salivation"]
    v["alsfrs_wo_peg"] = v["alsfrs_r_total"] - v["q3_swallowing"]
    v["delta_fs_wo_peg"] = ((44 - v["alsfrs_wo_peg"]) / m).where(m > 0)
    v["resp_wo_niv"] = v["q10_dyspnea"] + v["q11_orthopnea"]
    v["alsfrs_wo_niv"] = v["alsfrs_r_total"] - v["q12_resp_insufficiency"]
    v["delta_fs_wo_niv"] = ((44 - v["alsfrs_wo_niv"]) / m).where(m > 0)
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
    return out


def landmark_table(v: pd.DataFrame, features: list[str] = BASE_FEATURES,
                   id_col: str = "subject_id") -> pd.DataFrame:
    """Una fila per pacient amb les característiques a la PRIMERA visita (landmark)."""
    v = v.sort_values([id_col, "months_from_onset"])
    first = v.groupby(id_col).first()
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
