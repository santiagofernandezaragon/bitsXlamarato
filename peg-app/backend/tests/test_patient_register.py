"""El pacient es registra sol i el metge connecta la fitxa amb el seu nom d'usuari."""
from conftest import login

MARIA = {"username": "maria", "password": "secret1"}


def _register(client, **over):
    return client.post("/auth/register", json={**MARIA, **over})


def test_register_then_doctor_creates_the_record_with_the_username(client):
    r = _register(client)
    assert r.status_code == 201
    h_pat = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client.get("/auth/me", headers=h_pat).json()
    assert me["role"] == "patient" and me["patient_id"] is None
    assert client.get("/patients", headers=h_pat).json() == []          # encara no veu res
    assert client.get("/patients/1/summary", headers=h_pat).status_code == 403

    h = login(client, "dr-house", "docpw")
    p = client.post("/patients", json={"code": "P-300", "username": " maria "}, headers=h)
    assert p.status_code == 201, p.text
    pid = p.json()["id"]
    assert client.get(f"/patients/{pid}/summary", headers=h).json()["account_username"] == "maria"
    assert [x["id"] for x in client.get("/patients", headers=h_pat).json()] == [pid]   # sense tornar a entrar
    assert client.post(f"/patients/{pid}/entries", json={"date": "2026-02-01", "weight_kg": 70},
                       headers=h_pat).status_code == 201


def test_register_cannot_choose_role_nor_record(client):
    r = _register(client, role="admin", patient_id=1)
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["role"] == "patient" and me["patient_id"] is None


def test_register_rejects_taken_or_weak(client):
    assert _register(client, username="dr-house").status_code == 409
    assert _register(client, password="curta").status_code == 422
    assert _register(client, username="a").status_code == 422


def test_wrong_username_does_not_create_the_record(client):
    h = login(client, "dr-house", "docpw")
    for username, code in (("ningu", 404), ("dr-who", 404), ("pac1", 409)):   # no hi és / és metge / ja té fitxa
        r = client.post("/patients", json={"code": "P-300", "username": username}, headers=h)
        assert r.status_code == code, r.text
    assert "P-300" not in [p["code"] for p in client.get("/patients", headers=h).json()]


def test_link_and_unlink_an_existing_record(client):
    _register(client)
    h = login(client, "dr-house", "docpw")
    h_pat = login(client, "maria", "secret1")
    assert client.put("/patients/1/account", json={"username": "maria"}, headers=h).status_code == 409   # té pac1
    r = client.delete("/patients/1/account", headers=h)
    assert r.json() == {"username": "pac1", "patient_id": None}
    assert client.get("/patients", headers=login(client, "pac1", "patpw")).json() == []
    assert client.put("/patients/1/account", json={"username": "maria"}, headers=h).status_code == 200
    assert [p["id"] for p in client.get("/patients", headers=h_pat).json()] == [1]


def test_only_the_own_doctor_links_or_unlinks(client):
    _register(client)
    for who in (("dr-who", "docpw"), ("maria", "secret1"), ("pac1", "patpw")):
        h = login(client, *who)
        assert client.put("/patients/1/account", json={"username": "maria"}, headers=h).status_code == 403
        assert client.delete("/patients/1/account", headers=h).status_code == 403
