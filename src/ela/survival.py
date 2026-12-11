"""Pipeline de supervivència / temps fins a fita (mort, PEG, VNI).

    - Kaplan-Meier per lloc d'inici (bulbar vs espinal) + log-rank
    - Cox PH (lifelines) amb C-index en CV i hazard ratios amb IC del model final
Temps comptat des de la primera visita (landmark), en mesos.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold

from .config import RANDOM_STATE
from .features import features_for, survival_frame

# Per al Cox evitem variables redundants: totals (= suma de parts), estadis derivats
# i sumes parcials quan ja hi ha els ítems individuals.
_COX_DROP = {"alsfrs_r_total", "alsfrs_wo_peg", "alsfrs_wo_niv", "kings_stage_num", "mitos_stage",
             "bulbar_wo_peg", "resp_wo_niv"}


def cox_features(event: str) -> list[str]:
    return [f for f in features_for(event) if f not in _COX_DROP]


@dataclass
class SurvivalResult:
    event: str
    n: int
    n_events: int
    c_index_cv: float = np.nan
    c_index_folds: list = field(default_factory=list)
    summary: pd.DataFrame | None = None     # HR, IC 95%, p
    model: object = None
    data: pd.DataFrame | None = None
    features: list = field(default_factory=list)


def _impute(train: pd.DataFrame, other: pd.DataFrame, cols: list[str]):
    med = train[cols].median()
    return train.fillna({c: med[c] for c in cols}), other.fillna({c: med[c] for c in cols})


def run(visits: pd.DataFrame, event: str = "death", features: list[str] | None = None,
        penalizer: float = 0.01, n_splits: int = 5) -> SurvivalResult:
    from lifelines import CoxPHFitter
    from lifelines.utils import concordance_index

    features = features if features is not None else cox_features(event)
    df = survival_frame(visits, event, features=features)
    feats = [c for c in features if c in df.columns and df[c].notna().any() and df[c].nunique() > 1]
    df = df[["subject_id", "duration", "event", *feats]]
    res = SurvivalResult(event, len(df), int(df["event"].sum()), data=df, features=feats)
    if res.n_events < 10:
        raise ValueError(f"Massa pocs esdeveniments de '{event}' ({res.n_events}) per a un Cox.")

    cols = ["duration", "event", *feats]
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)  # 1 fila/pacient
    for tr, te in kf.split(df):
        a, b = _impute(df.iloc[tr], df.iloc[te], feats)
        cph = CoxPHFitter(penalizer=penalizer).fit(a[cols], "duration", "event")
        risk = cph.predict_partial_hazard(b[feats])
        res.c_index_folds.append(concordance_index(b["duration"], -risk, b["event"]))
    res.c_index_cv = float(np.mean(res.c_index_folds))

    full, _ = _impute(df, df, feats)
    res.model = CoxPHFitter(penalizer=penalizer).fit(full[cols], "duration", "event")
    s = res.model.summary
    res.summary = s[["exp(coef)", "exp(coef) lower 95%", "exp(coef) upper 95%", "p"]].rename(
        columns={"exp(coef)": "HR", "exp(coef) lower 95%": "HR_lo", "exp(coef) upper 95%": "HR_hi"})
    return res


def save_report(res: SurvivalResult, out_dir: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from lifelines import KaplanMeierFitter
    from lifelines.statistics import logrank_test

    out = Path(out_dir) / f"survival_{res.event}"
    out.mkdir(parents=True, exist_ok=True)
    df = res.data
    report = {"event": res.event, "n": res.n, "n_events": res.n_events,
              "c_index_cv": res.c_index_cv, "c_index_folds": res.c_index_folds,
              "features": res.features}

    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    if "bulbar_onset" in df and df["bulbar_onset"].nunique() == 2:
        groups = {"Bulbar": df["bulbar_onset"] == 1, "Espinal": df["bulbar_onset"] == 0}
        for label, mask in groups.items():
            kmf = KaplanMeierFitter().fit(df.loc[mask, "duration"], df.loc[mask, "event"], label=label)
            kmf.plot_survival_function(ax=ax)
            report[f"median_months_{label.lower()}"] = float(kmf.median_survival_time_)
        lr = logrank_test(df.loc[groups["Bulbar"], "duration"], df.loc[groups["Espinal"], "duration"],
                          df.loc[groups["Bulbar"], "event"], df.loc[groups["Espinal"], "event"])
        report["logrank_p"] = float(lr.p_value)
        ax.set_title(f"Kaplan-Meier · {res.event} (log-rank p={lr.p_value:.3g})")
    else:
        KaplanMeierFitter().fit(df["duration"], df["event"], label="Tots").plot_survival_function(ax=ax)
        ax.set_title(f"Kaplan-Meier · {res.event}")
    ax.set(xlabel="Mesos des de la primera visita", ylabel="Probabilitat sense fita")
    fig.tight_layout(); fig.savefig(out / "kaplan_meier.png", dpi=150); plt.close(fig)

    res.summary.to_csv(out / "cox_hazard_ratios.csv")
    fig, ax = plt.subplots(figsize=(6.5, 0.4 * len(res.summary) + 1.5))
    res.model.plot(hazard_ratios=True, ax=ax)
    ax.set_title(f"Cox · HR ({res.event})  C-index CV={res.c_index_cv:.2f}")
    fig.tight_layout(); fig.savefig(out / "cox_hazard_ratios.png", dpi=150); plt.close(fig)

    (out / "metrics.json").write_text(json.dumps(report, indent=2))
    return out
