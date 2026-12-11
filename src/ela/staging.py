"""Estadiatge King's i MiToS a partir de l'ALSFRS-R (columnes canòniques de `ela.alsfrs`).

MiToS (Chiò et al. 2015, Taula 1 de MiToS.pdf) — un domini es "perd" si:
    moviment      : q8_walking <= 1  O  q6_dressing <= 1
    deglució      : q3_swallowing <= 1
    comunicació   : q1_speech <= 1   I  q4_handwriting <= 1
    respiració    : q10_dyspnea <= 1 O  q12_resp_insufficiency <= 2
    estadi = nº de dominis perduts (0-4); 5 = mort.

King's (Roche et al. 2012; King_s.pdf). L'estimació des de l'ALSFRS-R segueix
Balendra et al. 2014 (Amyotroph Lateral Scler Frontotemporal Degener 15:279-284),
que NO és als PDFs del repte -> citar-lo al pitch:
    regió bulbar afectada        : algun de q1, q2, q3 < 4
    extremitat superior afectada : q4 < 4  O  q5 < 4
    extremitat inferior afectada : q8 < 4
    4A (necessitat de gastrostomia) : gastrostomy == True (s'ha respost l'ítem 5b)
    4B (necessitat de VNI)          : q10 == 0  O  q12 < 4
    estadi = 4B > 4A > nº de regions afectades (0-3); 5 = mort.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ MiToS
MITOS_DOMAINS = ["mitos_movement", "mitos_swallowing", "mitos_communication", "mitos_breathing"]


def mitos_domains(df: pd.DataFrame) -> pd.DataFrame:
    """Retorna un DataFrame booleà (NaN si no es pot determinar) amb els 4 dominis perduts."""
    def lost_or(a: pd.Series, b: pd.Series) -> pd.Series:
        # Perdut si qualsevol és True; desconegut només si cap és True i en falta algun
        res = (a | b).astype("boolean")
        unknown = (a.isna() | b.isna()) & ~(a.fillna(False) | b.fillna(False))
        return res.mask(unknown)

    def lost_and(a: pd.Series, b: pd.Series) -> pd.Series:
        res = (a & b).astype("boolean")
        unknown = (a.isna() | b.isna()) & ~(a.eq(False) | b.eq(False))
        return res.mask(unknown)

    def le(col: str, thr: int) -> pd.Series:
        return (df[col] <= thr).astype("boolean").mask(df[col].isna())

    return pd.DataFrame({
        "mitos_movement": lost_or(le("q8_walking", 1), le("q6_dressing", 1)),
        "mitos_swallowing": le("q3_swallowing", 1),
        "mitos_communication": lost_and(le("q1_speech", 1), le("q4_handwriting", 1)),
        "mitos_breathing": lost_or(le("q10_dyspnea", 1), le("q12_resp_insufficiency", 2)),
    }, index=df.index)


def mitos_stage(df: pd.DataFrame, dead: pd.Series | None = None) -> pd.Series:
    """Estadi MiToS 0-5 (Int64; <NA> si algun domini és indeterminable)."""
    dom = mitos_domains(df)
    stage = dom.astype("Int64").sum(axis=1, min_count=4).astype("Int64")
    stage = stage.mask(dom.isna().any(axis=1))
    if dead is not None:
        stage = stage.mask(dead.fillna(False).astype(bool), 5)
    return stage.rename("mitos_stage")


# ------------------------------------------------------------------ King's
KINGS_REGIONS = ["kings_bulbar", "kings_upper_limb", "kings_lower_limb"]


def kings_regions(df: pd.DataFrame) -> pd.DataFrame:
    def lt4(*cols: str) -> pd.Series:
        sub = df[list(cols)]
        res = (sub < 4).any(axis=1).astype("boolean")
        return res.mask(sub.isna().any(axis=1) & ~res)

    return pd.DataFrame({
        "kings_bulbar": lt4("q1_speech", "q2_salivation", "q3_swallowing"),
        "kings_upper_limb": lt4("q4_handwriting", "q5_cutting"),
        "kings_lower_limb": lt4("q8_walking"),
    }, index=df.index)


def kings_stage(df: pd.DataFrame, dead: pd.Series | None = None) -> pd.DataFrame:
    """Retorna dues columnes:
        kings_stage       : etiqueta '0','1','2','3','4A','4B','5' (o <NA>)
        kings_stage_num   : versió ordinal numèrica (4A i 4B -> 4) per a models
    """
    regions = kings_regions(df)
    n_regions = regions.astype("Int64").sum(axis=1, min_count=3)
    n_regions = n_regions.mask(regions.isna().any(axis=1))

    needs_niv = (df["q10_dyspnea"].eq(0) | df["q12_resp_insufficiency"].lt(4))
    needs_peg = df["gastrostomy"].fillna(False).astype(bool) if "gastrostomy" in df else pd.Series(False, index=df.index)

    label = n_regions.astype("string")
    label = label.mask(needs_peg, "4A")
    label = label.mask(needs_niv, "4B")
    num = pd.to_numeric(n_regions, errors="coerce").astype(float)
    num = num.mask(needs_peg | needs_niv, 4.0)
    if dead is not None:
        d = dead.fillna(False).astype(bool)
        label = label.mask(d, "5")
        num = num.mask(d, 5.0)
    return pd.DataFrame({"kings_stage": label, "kings_stage_num": num}, index=df.index)


def add_stages(df: pd.DataFrame, dead: pd.Series | None = None) -> pd.DataFrame:
    """Afegeix dominis MiToS, regions King's i els dos estadis."""
    return pd.concat(
        [df, mitos_domains(df), mitos_stage(df, dead), kings_regions(df), kings_stage(df, dead)],
        axis=1,
    )


def first_time_reaching(visits: pd.DataFrame, condition: pd.Series,
                        time_col: str = "months_from_onset", id_col: str = "subject_id") -> pd.DataFrame:
    """Per a cada pacient: primer temps en què `condition` és True (event=1) o última visita (event=0).

    Útil per construir targets de supervivència: p.ex. temps fins a King's 4A (PEG) o 4B (VNI).
    """
    tmp = visits[[id_col, time_col]].assign(_c=condition.fillna(False).astype(bool).values)
    tmp = tmp.sort_values([id_col, time_col])
    rows = []
    for sid, g in tmp.groupby(id_col):
        hit = g[g["_c"]]
        if len(hit):
            rows.append((sid, hit[time_col].iloc[0], 1))
        else:
            rows.append((sid, g[time_col].max(), 0))
    return pd.DataFrame(rows, columns=[id_col, "time", "event"]).astype({"event": int})
