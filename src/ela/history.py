"""Historial d'experiments: una línia JSON per execució a reports/<font>/history.jsonl.

NOMÉS mètriques agregades. Els camps es copien un a un dels resultats (mai l'objecte sencer),
de manera que les prediccions per pacient (`oof`, `data`) no hi poden arribar.

    run = new_run("run_pipelines", label)      # a l'inici: data i estat del codi que s'executa
    run["results"] += risk_rows(res)           # després de cada model
    append(run, reports)                       # al final
"""
from __future__ import annotations

import json
import math
import subprocess
from datetime import datetime
from pathlib import Path

from .config import ROOT

FILENAME = "history.jsonl"

# Mètriques comparables. +1: com més alta millor; -1: com més baixa millor; 0: neutra
METRICS = {"auc": 1, "c_index": 1, "auc_niv_before_peg": 1, "auc_macro_ovr": 1, "brier": -1,
           "n": 0, "prevalence": 0}
MAIN_METRICS = ["auc", "c_index", "auc_niv_before_peg"]
_SHORT = {"auc": "AUC", "c_index": "índex C", "auc_niv_before_peg": "AUC VNI<PEG",
          "auc_macro_ovr": "AUC macro", "brier": "Brier", "n": "n", "prevalence": "prev."}


# ---------------------------------------------------------------- escriptura
def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def new_run(script: str, label: str | None = None) -> dict:
    status = _git("status", "--porcelain")
    return {"timestamp": datetime.now().astimezone().isoformat(timespec="seconds"), "script": script,
            "label": label,
            "commit": _git("rev-parse", "--short", "HEAD"),
            "dirty": None if status is None else bool(status),   # canvis sense desar (o fitxers nous)
            "results": []}


def risk_rows(res) -> list[dict]:
    """Model estàtic (risk.RiskResult)."""
    return [{"analysis": "risc", "event": res.event, "horizon": res.horizon, "model": name,
             "n": res.n, "prevalence": res.prevalence,
             **{k: m[k] for k in ("auc", "auc_lo", "auc_hi", "brier")}}
            for name, m in res.metrics.items()]


def dynamic_rows(res) -> list[dict]:
    """Model dinàmic (dynamic.DynamicResult). n = landmarks; prevalença i Brier ponderats per pacient."""
    return [{"analysis": "dinàmic", "event": res.event, "horizon": res.horizon, "model": name,
             "n": res.n_rows, "n_patients": res.n_patients, "prevalence": res.prevalence,
             **{k: m[k] for k in ("auc", "auc_lo", "auc_hi", "brier")}}
            for name, m in res.metrics.items()]


def survival_rows(res) -> list[dict]:
    """Cox (survival.SurvivalResult)."""
    return [{"analysis": "superv.", "event": res.event, "horizon": None, "model": "cox",
             "n": res.n, "n_events": res.n_events, "c_index": res.c_index_cv}]


def competing_rows(res) -> list[dict]:
    """Model multiclasse "què arriba primer?" (competing.CompetingResult)."""
    return [{"analysis": "competitiu", "event": "first", "horizon": res.horizon, "model": name,
             "n": res.n_rows, "n_patients": res.n_patients,
             "auc_macro_ovr": m["auc_macro_ovr"], "auc_niv_before_peg": m.get("auc_niv_before_peg")}
            for name, m in res.metrics.items()]


def _plain(x):
    """Tipus JSON estàndard: escalars de numpy -> Python, NaN -> null."""
    x = x.item() if hasattr(x, "item") else x
    return None if isinstance(x, float) and not math.isfinite(x) else x


def append(run: dict, reports_dir: Path) -> Path:
    path = Path(reports_dir) / FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {**run, "results": [{k: _plain(x) for k, x in r.items()} for r in run["results"]]}
    line = json.dumps(record, ensure_ascii=False, allow_nan=False)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    return path


# ---------------------------------------------------------------- comparació
def load(path: Path) -> list[dict]:
    return [json.loads(s) for s in Path(path).read_text(encoding="utf-8").splitlines() if s.strip()]


def load_sources(reports_dir: Path, sources: list[str]) -> list[dict]:
    """Execucions d'una o més fonts. Si n'hi ha més d'una, per ordre de data i amb la font a l'etiqueta."""
    runs = []
    for source in sources:
        for run in load(Path(reports_dir) / source / FILENAME):
            if len(sources) > 1:
                run["label"] = f"{source}: {run['label'] or run['script']}"
            runs.append(run)
    return sorted(runs, key=lambda r: datetime.fromisoformat(r["timestamp"]))


def _cells(run: dict, metrics: list[str]) -> dict:
    """(capçalera 1, capçalera 2, mètrica) -> (valor, n, prevalença)."""
    out = {}
    for r in run["results"]:
        h = "" if r["horizon"] is None else f" {r['horizon']:g}m"
        for m in metrics:
            if r.get(m) is not None:
                out[f"{r['analysis']} {r['event']}{h}", f"{r['model']} {_SHORT[m]}", m] = (
                    r[m], r["n"], r.get("prevalence"))
    return out


def _format(metric: str, now: tuple, before: tuple | None) -> str:
    value = now[0]
    num = "d" if metric == "n" else ".3f"
    text = f"{value:{num}}"
    if before is None:
        return text
    # Arrodonim cada valor abans de restar: la diferència quadra amb el que es veu a la taula
    diff = value - before[0] if metric == "n" else round(round(value, 3) - round(before[0], 3), 3)
    if diff == 0:
        text += " ="
    else:
        sign = METRICS[metric] * diff
        text += f" {diff:+{num}}" + ("✓" if sign > 0 else "✗" if sign < 0 else "")
    if metric not in ("n", "prevalence") and now[1:] != before[1:]:
        text += "*"
    return text


def comparison(runs: list[dict], metrics: list[str] | None = None,
               last: int | None = None) -> tuple[list[tuple], list[list[str]]]:
    """(columnes, files). Les dues primeres columnes identifiquen l'execució.

    Cada valor es compara amb l'execució anterior QUE TÉ aquella mètrica (els dos scripts
    s'alternen i --events/--horizons poden variar). Les diferències es calculen abans de
    retallar a les `last` últimes, així la primera fila visible també en té.
    """
    cells = [_cells(r, metrics or MAIN_METRICS) for r in runs]
    start = max(0, len(runs) - last) if last else 0
    cols = list(dict.fromkeys(c for row in cells[start:] for c in row))
    previous, rows = {}, []
    for i, (run, row) in enumerate(zip(runs, cells)):
        if i >= start:
            commit = (run["commit"] or "?") + ("+" if run["dirty"] else "")
            rows.append([f"{run['timestamp'][:16].replace('T', ' ')} {commit}",
                         run["label"] or f"({run['script']})",
                         *[_format(c[2], row[c], previous.get(c)) if c in row else "·" for c in cols]])
        previous.update(row)
    return [("data i commit", ""), ("etiqueta", ""), *[c[:2] for c in cols]], rows


def render(columns: list[tuple], rows: list[list[str]], width: int = 120) -> str:
    """Taula de text. Si no hi cap d'ample, la parteix en blocs que repeteixen l'execució."""
    rows = [[r[0], r[1] if len(r[1]) <= 30 else r[1][:29] + "…", *r[2:]] for r in rows]
    lines = [[c[0] for c in columns], [c[1] for c in columns], *rows]
    w = [max(len(line[j]) for line in lines) for j in range(len(columns))]
    blocks, current = [], []
    for j in range(2, len(columns)):
        if current and w[0] + w[1] + 2 + sum(w[k] + 2 for k in [*current, j]) > width:
            blocks.append(current)
            current = []
        current.append(j)
    blocks.append(current)
    out = []
    for b in blocks:
        idx = [0, 1, *b]
        text = ["  ".join(line[j].ljust(w[j]) for j in idx).rstrip() for line in lines]
        out.append("\n".join([*text[:2], "  ".join("-" * w[j] for j in idx), *text[2:]]))
    return "\n\n".join(out)
