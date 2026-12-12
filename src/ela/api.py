"""API de predicció per a l'app (Contracte B de PLA_EQUIP.md).

Una sola funció, `predict_patient`, que l'app crida amb les visites d'UN pacient i que retorna,
a cada visita, la probabilitat de quin desenllaç arriba primer en H mesos (PEG, VNI o mort),
P(VNI abans que PEG), el semàfor de la finestra de gastrostomia i les variables que més pesen.

Fa servir el model multiclasse de riscos competitius (`competing.py`) desat per
`scripts/run_dynamic.py` a `models/<font>/competing_<H>m.joblib`. Si no hi ha cap model desat,
retorna valors provisionals amb `is_stub=True`, perquè l'app es pugui construir igualment.

Entrada: visites ja preparades amb `features.prepare_visits` (Contracte A). Les visites
posteriors a la primera PEG o VNI no tenen sentit per a aquesta pregunta i es marquen.
"""
from __future__ import annotations

import warnings
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .config import MODELS
from .features import niv_condition, peg_condition

T = "months_from_onset"
COLUMNS = ["months_from_onset", "p_peg", "p_niv", "p_death", "p_none", "p_niv_before_peg",
           "window", "top_features", "feature_contribs", "peg_contribs", "after_event", "is_stub"]

# Llindars PROVISIONALS del semàfor: cal acordar-los amb l'equip clínic (IDIBELL).
FVC_NIV_THRESHOLD = 50.0        # FVC % predit: criteri clàssic d'inici de VNI
P_NIV_BEFORE_PEG_HIGH = 0.5     # la respiració probablement arriba abans que la nutrició
# "Risc alt" és RELATIU al risc mitjà de la població a l'horitzó (desat amb el model com a
# `base_risk`): PEG primer en 6 mesos és ~8 % i VNI primer ~11 %, així que un llindar absolut
# de 0,30 no el passava quasi ningú (interpretacio.txt, punt 4).
RISK_RATIO_HIGH = 2.0           # >= 2 vegades el risc mitjà de la població
# Només si el model desat no porta `base_risk` (models antics): llindars absoluts d'abans
P_NIV_HIGH = 0.30
P_EVENT_SOON = 0.30

WINDOW_LABELS = ("oberta", "tancant-se", "risc elevat")

# Horitzó per defecte: 6 mesos. Fora de mostra discrimina millor que 12 (AUC macro 0,82 vs 0,76;
# "PEG primer" 0,86 vs 0,82; "VNI primer" 0,77 vs 0,72), amb el mateix calibratge, i fa servir
# més pacients (no cal seguiment de 12 mesos). El model de 12 mesos continua disponible.
DEFAULT_HORIZON = 6


@lru_cache(maxsize=8)
def _load(path: str) -> dict:
    import joblib
    return joblib.load(path)


def find_model(horizon: float = DEFAULT_HORIZON, source: str | None = None) -> Path | None:
    """Model desat per a l'horitzó; prioritza dades reals (proact) sobre sintètiques."""
    for src in ([source] if source else ["proact", "synthetic"]):
        p = MODELS / src / f"competing_{int(horizon)}m.joblib"
        if p.exists():
            return p
    return None


def thresholds(base_risk: dict | None = None) -> tuple[float, float]:
    """(llindar de VNI alta, llindar de PEG alta) a partir del risc mitjà de la població."""
    if base_risk and base_risk.get("niv") and base_risk.get("peg"):
        return RISK_RATIO_HIGH * base_risk["niv"], RISK_RATIO_HIGH * base_risk["peg"]
    return P_NIV_HIGH, P_EVENT_SOON


def window(p_niv_before_peg: float, p_niv: float, p_peg: float, fvc_pct: float = np.nan,
           base_risk: dict | None = None) -> str:
    """Semàfor de la finestra de gastrostomia (regla provisional, vegeu els llindars a dalt).

    "Alt" vol dir >= RISK_RATIO_HIGH vegades el risc mitjà de la població (`base_risk`).
    - risc elevat : FVC < 50 %, o la VNI és alta dins l'horitzó I arribaria abans que la PEG.
                    Si es vol gastrostomia, convé avançar-la ja (guia EAN: amb insuficiència
                    respiratòria establerta, primer la VNI i el procediment és més arriscat).
    - tancant-se  : el risc de PEG o de VNI és alt.
    - oberta      : cap risc alt; seguir revisant a cada visita.
    "La VNI arriba abans" NOMÉS compta si el risc de VNI també és alt: a PRO-ACT la VNI sol arribar
    primer (83 % de les visites), i sola posava gairebé tothom en ambre. Validat amb prediccions
    fora de mostra (6 m): verd 74 % (4,6 % PEG primer), ambre 12 % (43 %), vermell 14 % (47 % VNI primer).
    """
    niv_high, peg_high = thresholds(base_risk)
    if (not np.isnan(fvc_pct) and fvc_pct < FVC_NIV_THRESHOLD) or (
            p_niv >= niv_high and p_niv_before_peg >= P_NIV_BEFORE_PEG_HIGH):
        return WINDOW_LABELS[2]
    if p_niv >= niv_high or p_peg >= peg_high:
        return WINDOW_LABELS[1]
    return WINDOW_LABELS[0]


def _top_features_logistic(pipe, classes: list, features: list[str], X: pd.DataFrame,
                           k: int = 3) -> list[list[str]]:
    """Variables que més empenyen cap a 'VNI primer' vs 'PEG primer' a cada fila.

    Contribució = (coef_VNI - coef_PEG) * valor estandarditzat. El signe diu cap a on empeny.
    """
    if not ({1, 2} <= set(classes) and hasattr(pipe, "steps")):
        return [[] for _ in range(len(X))]
    imp, sc, lr = pipe.steps[0][1], pipe.steps[1][1], pipe.steps[-1][1]
    X_imp = imp.transform(X)
    Z = sc.transform(X_imp)
    beta = lr.coef_[classes.index(2)] - lr.coef_[classes.index(1)]
    contrib = Z * beta
    out = []
    for r, row in enumerate(contrib):
        idx = np.argsort(-np.abs(row))[:k]
        out.append([f"{features[i]} ({'→VNI' if row[i] > 0 else '→PEG'})" for i in idx])
    return out


def _contributions(pipe, classes: list, features: list[str], X: pd.DataFrame, towards: int,
                   against: int, k: int | None = 5) -> list[list[dict]]:
    """Contribucions NUMÈRIQUES per a l'app: [{feature, value, contribution, imputed}].

    contribution = (coef_towards - coef_against) * valor estandarditzat. És la part de
    log(P(towards) / P(against)) que aporta cada variable respecte d'un pacient amb els valors
    mitjans: + empeny cap a `towards`, - cap a `against`. Sumades totes (k=None), donen
    log(P(towards)/P(against)) menys la diferència d'interceptes.
    value = valor que ha vist el model (la mediana de la població si faltava: imputed=True).
    """
    if not ({towards, against} <= set(classes) and hasattr(pipe, "steps")):
        return [[] for _ in range(len(X))]
    imp, sc, lr = pipe.steps[0][1], pipe.steps[1][1], pipe.steps[-1][1]
    missing = X.isna().to_numpy()
    X_imp = imp.transform(X)
    Z = sc.transform(X_imp)
    beta = lr.coef_[classes.index(towards)] - lr.coef_[classes.index(against)]
    contrib = Z * beta
    out = []
    for r, row in enumerate(contrib):
        idx = np.argsort(-np.abs(row))[:k]
        out.append([{"feature": features[i], "value": float(X_imp[r, i]),
                     "contribution": float(row[i]), "imputed": bool(missing[r, i])} for i in idx])
    return out


def _top_features_detail(pipe, classes: list, features: list[str], X: pd.DataFrame,
                         k: int = 5) -> list[list[dict]]:
    """VNI primer (+) vs PEG primer (-): què decanta el semàfor.

    Són exactes: log(P_VNI / P_PEG) és el logit de P(VNI abans que PEG), i és lineal.
    """
    return _contributions(pipe, classes, features, X, towards=2, against=1, k=k)


def _p_peg(pipe, classes: list, A: pd.DataFrame) -> np.ndarray:
    P = pipe.predict_proba(A)
    P = P / P.sum(axis=1, keepdims=True)
    out = P[:, classes.index(1)].copy()
    if 4 in classes:                       # 'PEG i VNI alhora': meitat i meitat, com a predict_patient
        out += P[:, classes.index(4)] / 2
    return out


def _peg_contributions(pipe, classes: list, features: list[str], X: pd.DataFrame,
                       k: int = 5) -> list[list[dict]]:
    """Efecte de cada variable sobre P(PEG primer), en tant per u.

    contribution = P(PEG primer) del pacient - la que tindria si AQUELLA variable fos la mediana
    de la població (la resta igual). + la puja, - la baixa. Una variable sense dada (imputada amb
    la mediana) val 0. No sumen exactament P(PEG primer): el model és multiclasse (softmax).
    """
    if 1 not in classes or not hasattr(pipe, "steps"):
        return [[] for _ in range(len(X))]
    imp = pipe.steps[0][1]
    med = np.asarray(imp.statistics_, dtype=float)
    missing = X.isna().to_numpy()
    X_imp = pd.DataFrame(imp.transform(X), columns=features, index=X.index)
    base = _p_peg(pipe, classes, X_imp)
    n, m = X_imp.shape
    A = np.repeat(X_imp.to_numpy(), m, axis=0)            # fila r*m + j: pacient r amb j a la mediana
    for j in range(m):
        A[j::m, j] = med[j]
    alt = _p_peg(pipe, classes, pd.DataFrame(A, columns=features)).reshape(n, m)
    contrib = base[:, None] - alt
    out = []
    for r, row in enumerate(contrib):
        idx = np.argsort(-np.abs(row))[:k]
        out.append([{"feature": features[i], "value": float(X_imp.iat[r, i]),
                     "contribution": float(row[i]), "imputed": bool(missing[r, i])} for i in idx])
    return out


def _stub(vp: pd.DataFrame) -> pd.DataFrame:
    n = len(vp)
    return pd.DataFrame({"p_peg": [0.2] * n, "p_niv": [0.15] * n, "p_death": [0.05] * n,
                         "p_none": [0.6] * n, "top_features": [[] for _ in range(n)]})


def predict_patient(visits: pd.DataFrame, horizon: float = DEFAULT_HORIZON, model_path: str | Path | None = None,
                    model_name: str = "logistic") -> pd.DataFrame:
    """Prediccions a cada visita d'UN pacient. Retorna les columnes de `COLUMNS`.

    p_peg, p_niv, p_death : probabilitat que aquest desenllaç sigui el PRIMER dins `horizon` mesos
    p_none                : cap dels tres dins l'horitzó
    p_niv_before_peg      : p_niv / (p_niv + p_peg), "la respiració arriba abans?"
    window                : 'oberta' | 'tancant-se' | 'risc elevat'
    top_features          : 3 variables que més pesen en P(VNI abans que PEG) (model logístic)
    feature_contribs      : 5 contribucions numèriques a VNI primer (+) vs PEG primer (-)
    peg_contribs          : 5 variables que més mouen P(PEG primer) respecte de tenir-les a la mediana
    after_event           : True si la visita és posterior a la primera PEG o VNI detectada
    is_stub               : True si no hi havia model desat i els valors són provisionals
    """
    if visits["subject_id"].nunique() > 1:
        raise ValueError("predict_patient espera les visites d'un sol pacient")
    vp = visits.sort_values(T).reset_index(drop=True)

    path = Path(model_path) if model_path else find_model(horizon)
    base_risk = None
    if path is None:
        warnings.warn("No hi ha model desat: valors PROVISIONALS. "
                      "Executa `python scripts/run_dynamic.py --synthetic`.")
        out, stub = _stub(vp), True
        out["feature_contribs"] = [[] for _ in range(len(vp))]
        out["peg_contribs"] = [[] for _ in range(len(vp))]
    else:
        bundle = _load(str(path))
        model, classes, feats = bundle["models"][model_name], bundle["classes"], bundle["features"]
        base_risk = bundle.get("base_risk")
        X = vp.reindex(columns=feats).astype(float)
        P = model.predict_proba(X)
        P = P / P.sum(axis=1, keepdims=True)
        col = {c: P[:, i] for i, c in enumerate(classes)}
        zero = np.zeros(len(vp))
        both = col.get(4, zero) / 2      # 'PEG i VNI a la mateixa visita': ordre desconegut, meitat i meitat
        out = pd.DataFrame({"p_peg": col.get(1, zero) + both, "p_niv": col.get(2, zero) + both,
                            "p_death": col.get(3, zero), "p_none": col.get(0, zero)})
        out["top_features"] = (_top_features_logistic(model, classes, feats, X)
                               if model_name == "logistic" else [[] for _ in range(len(vp))])
        out["feature_contribs"] = (_top_features_detail(model, classes, feats, X)
                                   if model_name == "logistic" else [[] for _ in range(len(vp))])
        out["peg_contribs"] = (_peg_contributions(model, classes, feats, X)
                               if model_name == "logistic" else [[] for _ in range(len(vp))])
        stub = False

    out.insert(0, T, vp[T].values)
    denom = out["p_niv"] + out["p_peg"]
    out["p_niv_before_peg"] = (out["p_niv"] / denom).where(denom > 0, 0.5)
    fvc = vp["fvc_pct"] if "fvc_pct" in vp else pd.Series(np.nan, index=vp.index)
    out["window"] = [window(a, b, c, f, base_risk) for a, b, c, f in
                     zip(out["p_niv_before_peg"], out["p_niv"], out["p_peg"], fvc.astype(float))]
    had_event = (peg_condition(vp).fillna(False).astype(bool)
                 | niv_condition(vp).fillna(False).astype(bool)).cummax()
    out["after_event"] = had_event.values
    out["is_stub"] = stub
    return out[COLUMNS]
