"""Prioritat 2 · Riscos competitius: PEG, VNI o mort, quina arriba primer?

"La respiració es deteriorarà abans?" és literalment una pregunta de riscos competitius
(xerrada del Dr. Caravaca). Tractar la mort com a censura (Kaplan-Meier) SOBREESTIMA el risc.

1. Descriptiu: incidència acumulada (Aalen-Johansen) del PRIMER desenllaç des de la 1a visita,
   en total i per lloc d'inici (bulbar vs espinal).
2. Predictiu i dinàmic: a cada visita, P(PEG primer / VNI primer / mort primer / cap) en H mesos,
   amb un model multiclasse (logística multinomial i XGBoost), validat per pacient.

Codis de desenllaç: 0 cap (censurat o lliure a H), 1 PEG primer, 2 VNI primer, 3 mort primer,
4 PEG i VNI detectades a la mateixa visita (no sabem l'ordre: censura per intervals).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .config import RANDOM_STATE
from .evaluation import group_folds
from .features import GRACE_MONTHS, event_times, features_for

ID, T = "subject_id", "months_from_onset"
OUTCOMES = {0: "cap", 1: "PEG primer", 2: "VNI primer", 3: "mort primer", 4: "PEG i VNI alhora"}


def _first_event_after(ev: pd.DataFrame, s: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Per a cada fila (pacient amb landmark s): temps i codi del primer desenllaç posterior a s."""
    peg, niv, death, last = ev["peg"], ev["niv"], ev["death"], ev["last_visit"]
    death_ok = death.where(death <= last + GRACE_MONTHS)        # mort "coneguda" (vegeu GRACE_MONTHS)
    times = pd.concat([peg, niv, death_ok], axis=1, keys=["peg", "niv", "death"])
    times = times.where(times.gt(s, axis=0))
    t_first = times.min(axis=1)
    code = pd.Series(0, index=times.index)
    is_peg, is_niv = times["peg"].eq(t_first), times["niv"].eq(t_first)
    code[is_peg] = 1
    code[is_niv] = 2
    code[is_peg & is_niv] = 4
    code[times["death"].eq(t_first) & ~is_peg & ~is_niv] = 3
    return t_first, code


# ---------------------------------------------------------------- 1. Aalen-Johansen
def first_event_frame(v: pd.DataFrame) -> pd.DataFrame:
    """Una fila per pacient lliure de PEG i VNI a la 1a visita: durada (mesos) i codi del primer desenllaç."""
    ev = event_times(v)
    first = v.sort_values(T).groupby(ID).first()
    t0 = first[T]
    free = ~((ev["peg"] <= t0) | (ev["niv"] <= t0))
    ev, t0 = ev[free], t0[free]
    t_first, code = _first_event_after(ev, t0)
    duration = t_first.where(code > 0, ev["last_visit"]) - t0
    out = pd.DataFrame({"duration": duration, "code": code,
                        "bulbar_onset": first.loc[free.index[free], "bulbar_onset"]})
    return out[out["duration"] > 0].reset_index()


def cumulative_incidence(df: pd.DataFrame, horizons=(6, 12, 24)) -> tuple[dict, pd.DataFrame]:
    """CIF d'Aalen-Johansen per a cada desenllaç. Retorna (corbes, taula a horitzons)."""
    import warnings
    from lifelines import AalenJohansenFitter

    warnings.filterwarnings("ignore", message=".*[Tt]ied event times.*")  # lifelines desempata sol
    curves, rows = {}, []
    for k in (1, 2, 3, 4):
        if not (df["code"] == k).any():
            continue
        ajf = AalenJohansenFitter(calculate_variance=False, seed=RANDOM_STATE)
        ajf.fit(df["duration"], df["code"], event_of_interest=k)
        cif = ajf.cumulative_density_.iloc[:, 0]
        curves[k] = cif
        rows.append({"desenllaç": OUTCOMES[k], "n": int((df["code"] == k).sum()),
                     **{f"CIF {h}m": float(cif[cif.index <= h].iloc[-1]) if (cif.index <= h).any() else 0.0
                        for h in horizons}})
    return curves, pd.DataFrame(rows)


# ---------------------------------------------------------------- 2. Model dinàmic multiclasse
def dynamic_first_dataset(v: pd.DataFrame, horizon: float, features: list[str] | None = None) -> pd.DataFrame:
    """Una fila per (pacient, visita) sense PEG ni VNI encara; target = primer desenllaç dins (s, s+H]."""
    feats = [c for c in (features or features_for("first", dynamic=True)) if c in v.columns]
    ev = event_times(v)
    d = v[[ID, *feats]].assign(_t=v[T])
    evr = ev.loc[d[ID]].set_index(d.index)
    s = d["_t"]
    before = (evr["peg"] <= s) | (evr["niv"] <= s)
    t_first, code = _first_event_after(evr, s)
    within = code.gt(0) & (t_first <= s + horizon)
    followed = evr["last_visit"] >= s + horizon
    keep = ~before & (within | followed)
    out = d[keep].copy()
    out["target"] = np.where(within[keep], code[keep], 0)
    out["weight"] = 1.0 / out.groupby(ID)[ID].transform("size")
    return out.reset_index(drop=True)


def _models() -> dict:
    from xgboost import XGBClassifier
    return {
        "logistic": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                  LogisticRegression(max_iter=2000)),
        # Imputació igual que la logística: que falti una dada no ha de ser senyal (vegeu risk.py)
        "xgboost": make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                 XGBClassifier(n_estimators=300, max_depth=3, learning_rate=0.05,
                                               subsample=0.8, colsample_bytree=0.8,
                                               objective="multi:softprob", eval_metric="mlogloss",
                                               random_state=RANDOM_STATE, n_jobs=-1)),
    }


def _fit(model, X, y, w):
    if hasattr(model, "steps"):
        model.fit(X, y, **{f"{model.steps[-1][0]}__sample_weight": w})
    else:
        model.fit(X, y, sample_weight=w)


@dataclass
class CompetingResult:
    horizon: float
    classes: list                      # codis originals en l'ordre de les columnes de probabilitat
    n_rows: int
    n_patients: int
    class_counts: dict
    features: list
    metrics: dict = field(default_factory=dict)
    oof: pd.DataFrame | None = None
    models: dict = field(default_factory=dict)
    base_risk: dict = field(default_factory=dict)   # risc mitjà (pesos per pacient): referència del semàfor


def run_dynamic(v: pd.DataFrame, horizon: float = 12, features: list[str] | None = None,
                n_splits: int = 5, min_class_size: int = 20) -> CompetingResult:
    data = dynamic_first_dataset(v, horizon, features)
    # Classes massa petites (p.ex. 'PEG i VNI alhora') -> fora, i ho diem
    counts = data["target"].value_counts()
    small = counts[counts < min_class_size].index
    if len(small):
        print(f"[competing] classes amb < {min_class_size} casos excloses: "
              f"{[OUTCOMES[int(k)] for k in small]}")
        data = data[~data["target"].isin(small)].reset_index(drop=True)
    classes = sorted(data["target"].unique())
    y = data["target"].map({c: i for i, c in enumerate(classes)})
    feats = [c for c in data.columns if c not in {ID, "_t", "target", "weight"}]
    X, w, groups = data[feats], data["weight"], data[ID]

    res = CompetingResult(horizon, [int(c) for c in classes], len(data), groups.nunique(),
                          {OUTCOMES[int(c)]: int(n) for c, n in data["target"].value_counts().items()}, feats)
    share = lambda k: float(np.average(data["target"] == k, weights=w))
    both = share(4) / 2              # 'PEG i VNI alhora' es reparteix com a l'API
    res.base_risk = {"peg": share(1) + both, "niv": share(2) + both, "death": share(3)}
    oof = data[[ID, "_t"]].rename(columns={"_t": T}).assign(target=data["target"], visit_idx=data.get("visit_idx", 0))
    for name, model in _models().items():
        P = np.zeros((len(y), len(classes)))
        for tr, te in group_folds(y, groups, n_splits):
            m = clone(model)
            _fit(m, X.iloc[tr], y.iloc[tr], w.iloc[tr])
            P[te] = m.predict_proba(X.iloc[te])
        P = P / P.sum(axis=1, keepdims=True)  # XGBoost (float32) pot no sumar exactament 1
        per_class = {OUTCOMES[int(c)]: float(roc_auc_score((y == i).astype(int), P[:, i]))
                     for i, c in enumerate(classes)}
        res.metrics[name] = {"auc_macro_ovr": float(np.mean(list(per_class.values()))),
                             "auc_per_class": per_class,
                             "log_loss": float(log_loss(y, P, labels=list(range(len(classes)))))}
        for i, c in enumerate(classes):
            oof[f"p_{name}_{c}"] = P[:, i]
        final = clone(model)
        _fit(final, X, y, w)
        res.models[name] = final

    # Pregunta clau del repte: entre qui té PEG o VNI dins H, encertem quina arriba primer?
    pv = data["target"].isin([1, 2])
    if pv.sum() > 10 and {1, 2} <= set(classes):
        i1, i2 = classes.index(1), classes.index(2)
        for name in res.models:
            score = oof.loc[pv, f"p_{name}_2"] / (oof.loc[pv, f"p_{name}_1"] + oof.loc[pv, f"p_{name}_2"])
            res.metrics[name]["auc_niv_before_peg"] = float(roc_auc_score(data.loc[pv, "target"].eq(2), score))
    res.oof = oof
    return res


def predict_patient(model, classes: list, features: list[str], visits_patient: pd.DataFrame) -> pd.DataFrame:
    """Probabilitats de cada desenllaç a H mesos, a cada visita d'un pacient (per a l'app)."""
    vp = visits_patient.sort_values(T)
    P = model.predict_proba(vp.reindex(columns=features))
    return pd.DataFrame(P, index=vp[T].values, columns=[OUTCOMES[c] for c in classes])


# ---------------------------------------------------------------- informes
COLORS = {1: "#E07A1F", 2: "#2C7FB8", 3: "#555555", 4: "#9E5FB0", 0: "#BBBBBB"}


def save_report(fe: pd.DataFrame, res: CompetingResult | None, out_dir: Path,
                model_dir: Path | None = None, example_visits: pd.DataFrame | None = None) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out_dir) / (f"competing_{int(res.horizon)}m" if res is not None else "competing")
    out.mkdir(parents=True, exist_ok=True)
    report = {}

    # 1. CIF total i per lloc d'inici
    groups = {"Tots": fe}
    if fe["bulbar_onset"].nunique() == 2:
        groups.update({"Inici bulbar": fe[fe["bulbar_onset"] == 1], "Inici espinal": fe[fe["bulbar_onset"] == 0]})
    fig, axes = plt.subplots(1, len(groups), figsize=(5 * len(groups), 4.2), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, (label, g) in zip(axes, groups.items()):
        curves, table = cumulative_incidence(g)
        report[label] = table.to_dict(orient="records")
        for k, cif in curves.items():
            ax.step(cif.index, cif.values, where="post", color=COLORS[k], label=OUTCOMES[k])
        ax.set(title=f"{label} (n={len(g)})", xlabel="Mesos des de la 1a visita")
    axes[0].set_ylabel("Incidència acumulada (primer desenllaç)")
    axes[0].legend(fontsize=8)
    fig.suptitle("Què arriba primer? Aalen-Johansen (riscos competitius)")
    fig.tight_layout(); fig.savefig(out / "cif_first_event.png", dpi=150); plt.close(fig)

    if res is not None:
        report["dynamic_model"] = {"horizon_months": res.horizon, "n_rows": res.n_rows,
                                   "n_patients": res.n_patients, "class_counts": res.class_counts,
                                   "base_risk": res.base_risk,
                                   "features": res.features, "models": res.metrics}
        if example_visits is not None:
            ev = event_times(example_visits)
            t_ev = example_visits[ID].map(ev[["peg", "niv"]].min(axis=1))
            before = t_ev.isna() | (example_visits[T] < t_ev)          # encara sense PEG ni VNI
            pats = [(sid, g) for sid, g in example_visits[before].groupby(ID) if len(g) >= 2][:4]
            fig, axes = plt.subplots(1, len(pats), figsize=(4 * len(pats), 3.6), sharey=True)
            for ax, (sid, g) in zip(np.atleast_1d(axes), pats):
                P = predict_patient(res.models["logistic"], res.classes, res.features, g)
                ax.stackplot(P.index, P.T.values, labels=P.columns,
                             colors=[COLORS[c] for c in res.classes], alpha=0.85)
                ax.set(title=f"Pacient {sid}", xlabel="Mesos des de l'inici", ylim=(0, 1))
            ax.margins(x=0)
            np.atleast_1d(axes)[0].set_ylabel(f"Probabilitat en {res.horizon:g} mesos")
            h, l = np.atleast_1d(axes)[0].get_legend_handles_labels()
            fig.legend(h, l, loc="lower center", ncol=len(l), fontsize=8, frameon=False)
            fig.tight_layout(rect=(0, 0.08, 1, 1)); fig.savefig(out / "patient_first_event_probs.png", dpi=150); plt.close(fig)
        if model_dir is not None:
            import joblib
            Path(model_dir).mkdir(parents=True, exist_ok=True)
            joblib.dump({"models": res.models, "classes": res.classes, "features": res.features,
                         "horizon": res.horizon, "metrics": res.metrics, "base_risk": res.base_risk},
                        Path(model_dir) / f"competing_{int(res.horizon)}m.joblib")

    (out / "metrics.json").write_text(json.dumps(report, indent=2, default=float))
    return out
