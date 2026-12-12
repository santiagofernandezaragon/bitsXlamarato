"""Les simulacions no substitueixen la predicció real i cada predicció porta la data de la seva visita."""
from datetime import date

from conftest import login

from app.db_models import Prediction

VISITS = [("2026-01-10", 11), ("2026-04-10", 9), ("2026-07-10", 7)]


def _visit(client, h, when, bulbar, **extra):
    r = client.post("/patients/1/visits", headers=h,
                    json={"date": when, "bulbar_alsfrs": bulbar, "fvc_pct": 90, "weight_kg": 70, **extra})
    assert r.status_code == 201, r.text
    assert r.json()["prediction_error"] is None
    return r.json()


def _summary(client, h):
    return client.get("/patients/1/summary", headers=h).json()


def _curve(client, h):
    return client.get("/patients/1/predictions", headers=h).json()


def test_simulation_does_not_replace_the_real_prediction(client, db):
    h = login(client, "dr-house", "docpw")
    _visit(client, h, *VISITS[0])
    before, curve = _summary(client, h), _curve(client, h)
    r = client.post("/patients/1/predictions", json={"fvc_pct": 35, "bulbar": 2}, headers=h).json()
    assert r["triggered_by"] == "simulation"
    assert r["prediction"]["prob_peg_6m"] != before["latest_prediction"]["prob_peg_6m"]
    assert _summary(client, h) == before
    assert _curve(client, h) == curve
    # queda registrada a la taula, marcada com a simulació
    assert db.query(Prediction).filter(Prediction.triggered_by == "simulation").count() == 1


def test_stale_fallback_is_never_a_simulation(client, monkeypatch):
    import app.services.prediction as svc
    h = login(client, "dr-house", "docpw")
    real = _visit(client, h, *VISITS[0])["prediction"]
    client.post("/patients/1/predictions", json={"fvc_pct": 35, "bulbar": 2}, headers=h)
    monkeypatch.setattr(svc, "get_provider", lambda: (_ for _ in ()).throw(RuntimeError("caigut")))
    r = client.post("/patients/1/predictions", headers=h).json()
    assert r["prediction_stale"] and r["prediction"] == real


def test_predictions_use_the_visit_date(client, db):
    h = login(client, "dr-house", "docpw")
    for v in VISITS:
        _visit(client, h, *v)
    assert [p["landmark_date"] for p in _curve(client, h)] == [d for d, _ in VISITS]
    assert _summary(client, h)["latest_prediction_at"] == VISITS[-1][0]


def test_late_entered_visit_keeps_the_newest_prediction_current(client, db):
    """Entrar una visita antiga oblidada: la seva predicció no veu el futur i la vigent es recalcula."""
    h = login(client, "dr-house", "docpw")
    _visit(client, h, *VISITS[0])
    _visit(client, h, *VISITS[2])
    body = _visit(client, h, *VISITS[1])
    rows = db.query(Prediction).order_by(Prediction.id).all()
    assert [r.landmark_date.isoformat() for r in rows] == [
        VISITS[0][0], VISITS[2][0], VISITS[1][0], VISITS[2][0]]
    assert [x["date"] for x in rows[2].payload_enviat["history"]] == [VISITS[0][0], VISITS[1][0]]
    assert len(rows[3].payload_enviat["history"]) == 3
    s = _summary(client, h)
    assert s["latest_prediction_at"] == VISITS[2][0] and s["latest_prediction"] == body["prediction"]


def test_old_visit_after_a_recalculation_updates_the_current_prediction(client, db):
    h = login(client, "dr-house", "docpw")
    _visit(client, h, *VISITS[0])
    client.post("/patients/1/predictions", headers=h)              # avui
    _visit(client, h, *VISITS[1])
    s = _summary(client, h)
    assert s["latest_prediction_at"] == date.today().isoformat()
    assert len(db.get(Prediction, s["latest_prediction_db_id"]).payload_enviat["history"]) == 2


def test_old_visit_of_a_patient_with_peg_is_predicted_after_the_peg(client):
    h = login(client, "dr-house", "docpw")
    client.patch("/patients/1", json={"peg_date": "2026-03-01"}, headers=h)
    _visit(client, h, *VISITS[0])
    assert _summary(client, h)["latest_prediction_at"] == "2026-03-01"


def test_patient_entry_uses_its_own_date(client):
    h = login(client, "dr-house", "docpw")
    _visit(client, h, *VISITS[0])
    client.post("/patients/1/entries", json={"date": "2026-02-01", "weight_kg": 69}, headers=h)
    assert [p["landmark_date"] for p in _curve(client, h)] == [VISITS[0][0], "2026-02-01"]
