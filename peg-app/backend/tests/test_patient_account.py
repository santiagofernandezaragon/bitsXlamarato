"""Compte del pacient: el crea el seu metge (o l'admin) i queda lligat a una sola fitxa."""
from conftest import login

NEW = {"username": " maria ", "password": "secret1"}


def _new_patient(client, h):
    return client.post("/patients", json={"code": "P-300"}, headers=h).json()["id"]


def test_doctor_gives_access_and_the_patient_can_log_in(client):
    h = login(client, "dr-house", "docpw")
    pid = _new_patient(client, h)
    assert client.get(f"/patients/{pid}/summary", headers=h).json()["account_username"] is None
    r = client.post(f"/patients/{pid}/account", json=NEW, headers=h)
    assert r.status_code == 201 and r.json() == {"username": "maria", "patient_id": pid}
    assert client.get(f"/patients/{pid}/summary", headers=h).json()["account_username"] == "maria"
    h_pat = login(client, "maria", "secret1")
    assert client.get("/auth/me", headers=h_pat).json()["role"] == "patient"
    assert [p["id"] for p in client.get("/patients", headers=h_pat).json()] == [pid]


def test_only_the_own_doctor_or_admin_can_give_access(client):
    h = login(client, "dr-house", "docpw")
    pid = _new_patient(client, h)
    url = f"/patients/{pid}/account"
    assert client.post(url, json=NEW).status_code == 401
    assert client.post(url, json=NEW, headers=login(client, "dr-who", "docpw")).status_code == 403
    assert client.post(url, json=NEW, headers=login(client, "pac1", "patpw")).status_code == 403
    h_admin = login(client, "admin", "adminpw")
    assert client.post("/patients/9999/account", json=NEW, headers=h_admin).status_code == 404
    assert client.post(url, json=NEW, headers=h_admin).status_code == 201


def test_one_account_per_patient_and_unique_username(client):
    h = login(client, "dr-house", "docpw")
    pid = _new_patient(client, h)
    r = client.post("/patients/1/account", json=NEW, headers=h)          # P-001 ja té l'usuari pac1
    assert r.status_code == 409 and "ja té un compte" in r.text
    r = client.post(f"/patients/{pid}/account", json={**NEW, "username": "dr-who"}, headers=h)
    assert r.status_code == 409 and "ja existeix" in r.text


def test_weak_credentials_are_rejected(client):
    h = login(client, "dr-house", "docpw")
    pid = _new_patient(client, h)
    for bad in ({"password": "curta"}, {"username": "  a "}, {"password": "à" * 60}):
        assert client.post(f"/patients/{pid}/account", json={**NEW, **bad}, headers=h).status_code == 422, bad
