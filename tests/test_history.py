"""Proves de l'historial d'experiments."""
import json

import numpy as np
import pandas as pd
import pytest

from ela import history
from ela.competing import CompetingResult
from ela.dynamic import DynamicResult
from ela.risk import RiskResult
from ela.survival import SurvivalResult

SECRET = "PACIENT_123"


def metrics(auc, brier):
    return {"logistic": {"auc": auc, "auc_lo": auc - .05, "auc_hi": auc + .05, "brier": brier}}


def run_with(rows, label=None):
    return {**history.new_run("run_pipelines", label), "results": rows}


def risk_run(auc, brier=0.2, n=100, label=None):
    return run_with(history.risk_rows(RiskResult("peg", 6.0, n, 0.4, metrics(auc, brier))), label)


def test_history_has_aggregates_and_nothing_per_patient(tmp_path):
    patients = pd.DataFrame({"subject_id": [SECRET], "p_logistic": [0.123456]})
    run = history.new_run("run_pipelines", "prova")
    run["results"] += history.risk_rows(RiskResult("peg", 6.0, 100, 0.4, metrics(0.8, 0.2), oof=patients))
    run["results"] += history.dynamic_rows(DynamicResult("niv", 12.0, 300, 90, 0.3, [], metrics(0.7, 0.1),
                                                         metrics_by_visit=patients, oof=patients))
    run["results"] += history.survival_rows(SurvivalResult("death", 100, 20, np.float64(0.65), data=patients))
    run["results"] += history.competing_rows(CompetingResult(
        12.0, [0, 1, 2], 300, 90, {}, [],
        {"logistic": {"auc_macro_ovr": 0.7, "auc_niv_before_peg": np.nan}}, oof=patients))

    path = history.append(run, tmp_path / "proact")          # crea la carpeta
    history.append(run, tmp_path / "proact")                 # afegeix, no sobreescriu
    text = path.read_text()
    assert len(text.splitlines()) == 2
    assert SECRET not in text and "0.123456" not in text
    rec = json.loads(text.splitlines()[0])
    assert {"timestamp", "commit", "dirty", "label"} <= set(rec) and rec["label"] == "prova"
    assert all(not isinstance(x, (list, dict)) for r in rec["results"] for x in r.values())
    r, d, s, c = rec["results"]
    assert [r[k] for k in ("n", "prevalence", "auc", "auc_lo", "auc_hi", "brier")] == pytest.approx(
        [100, 0.4, 0.8, 0.75, 0.85, 0.2])
    assert (d["n"], d["n_patients"]) == (300, 90)
    assert s["c_index"] == 0.65
    assert c["auc_niv_before_peg"] is None                   # NaN -> null (JSON vàlid)


def test_comparison_marks_difference_with_previous_run():
    other = run_with(history.survival_rows(SurvivalResult("peg", 100, 20, 0.6)))
    runs = [risk_run(0.70, 0.20), other, risk_run(0.75, 0.18), risk_run(0.72, 0.18, n=101)]

    cols, rows = history.comparison(runs)
    j = cols.index(("risc peg 6m", "logistic AUC"))
    # La 3a es compara amb la 1a: la 2a no té aquesta mètrica. A la 4a canvia la n.
    assert [r[j] for r in rows] == ["0.700", "·", "0.750 +0.050✓", "0.720 -0.030✗*"]

    _, rows = history.comparison(runs, ["brier"])            # al Brier, baixar és millorar
    assert [r[2] for r in rows] == ["0.200", "·", "0.180 -0.020✓", "0.180 =*"]


def test_last_keeps_difference_with_hidden_run():
    _, rows = history.comparison([risk_run(0.70), risk_run(0.75, label="nova")], last=1)
    assert len(rows) == 1 and rows[0][1:] == ["nova", "0.750 +0.050✓"]


def test_render_splits_wide_tables():
    cols = [("data i commit", ""), ("etiqueta", ""), *[(f"columna {i}", "AUC") for i in range(10)]]
    text = history.render(cols, [["avui abc", "prova", *["0.700"] * 10]], width=60)
    assert max(map(len, text.splitlines())) <= 60
    assert all(f"columna {i}" in text for i in range(10))
