"""Pantalla «Dades d'hospital»: només admin, no desa dades i no toca el model de l'app."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from conftest import login

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from make_demo_hospital import make

from app.models.artifact import artifact_path
from app.routers import hospital as router


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make(tmp_path_factory.mktemp("h"))[:2]


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.delenv("PROACT_DATA_DIR", raising=False)
    monkeypatch.setattr(router, "_model_out", lambda: tmp_path / "hospital" / "m.joblib")


def send(client, path, h, what="check", mapping=None, name=None):
    data = {"mapping": json.dumps(mapping)} if mapping else {}
    content = path.read_bytes() if isinstance(path, Path) else path
    return client.post(f"/hospital/{what}", headers=h, data=data, files={"file": (name or path.name, content)})


def test_only_admin(client, demo):
    for user, pw in [("dr-house", "docpw"), ("pac1", "patpw")]:
        h = login(client, user, pw)
        assert send(client, demo[0], h).status_code == 403
        assert client.get("/hospital/model", headers=h).status_code == 403
    assert send(client, demo[0], {}).status_code == 401


def test_check_both_formats(client, demo):
    h = login(client, "admin", "adminpw")
    a, b = (send(client, p, h).json() for p in demo)
    assert a["ok"] and b["ok"] and (a["format"], b["format"]) == ("long", "wide")
    assert a["results"] == b["results"] and a["outcomes"]["peg"] > 10
    assert a["results"][router.APP_MODEL]["peg"]["auc"][0] > 0.7
    assert {"column": "Médico", "n_columns": 1} in a["ignored"]
    assert {"column": "pes", "n_columns": 12, "variable": "weight_kg", "manual": False} in b["mapping"]
    assert client.get("/patients", headers=h).json() and len(client.get("/patients", headers=h).json()) == 2


def test_missing_column_can_be_fixed_from_the_table(client, demo):
    h = login(client, "admin", "adminpw")
    csv = demo[0].read_bytes().replace(b"Fecha visita", b"Cita").replace(b"NHC", b"Clave")
    r = send(client, csv, h, name="x.csv").json()
    assert not r["ok"] and r["missing"] == ["subject_id", "visit_date"]
    assert {"Cita", "Clave"} <= {c["column"] for c in r["ignored"]}
    r = send(client, csv, h, name="x.csv", mapping={"Cita": "visit_date", "Clave": "subject_id"}).json()
    assert r["ok"] and r["n_patients"] == 140


def test_train_leaves_the_app_model_untouched(client, demo):
    h = login(client, "admin", "adminpw")
    assert client.get("/hospital/model", headers=h).status_code == 404
    digest = lambda: hashlib.sha256(artifact_path().read_bytes()).hexdigest()
    before = digest()
    r = send(client, demo[1], h, "train").json()
    assert r["trained"]["name"] == "Hospital sol" and set(r["results"]) == {router.APP_MODEL, "Hospital sol"}
    assert digest() == before
    assert client.get("/hospital/model", headers=h).status_code == 200


def test_bad_files(client):
    h = login(client, "admin", "adminpw")
    assert send(client, b"x", h, name="x.pdf").status_code == 400
    assert send(client, b"no soc un excel", h, name="x.xlsx").status_code == 400
    r = send(client, b"NHC777,63.7\nNHC888,81.3\n", h, name="x.csv")
    assert r.status_code == 200 and not r.json()["ok"] and "NHC777" not in r.text
