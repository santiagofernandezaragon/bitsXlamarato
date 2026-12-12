# App PEG-ALS (Fase 1)

Projecte base segons `appspecs.md` (Fase 1): docker-compose amb PostgreSQL, backend
FastAPI + SQLAlchemy i frontend React + TS + Vite + Tailwind.

## Arrencar

```bash
cp .env.example .env        # i canvia la contrasenya
docker compose up --build
```

- Frontend: http://localhost:5173 (pàgina que crida `/api/health` i mostra la resposta)
- Backend: http://localhost:8000/health
- API docs: http://localhost:8000/docs

## Estructura

```
peg-app/
  docker-compose.yml
  backend/        FastAPI + SQLAlchemy (ORM = esquema del punt 6 d'appspecs.md)
  frontend/       React + TS + Vite + Tailwind + Recharts
```

## Revisió pròpia contra appspecs.md (Fase 7)

Fet: 3.1 formulari visita amb validacions · 3.2 interpretació (risc, temps, confiança,
explicació, contribucions) · 3.3 gràfics (corba de risc, evolució, contribucions) ·
3.4 formulari de feedback estructurat + llista de pendents · 3.5 recàlcul + what-if ·
3.6 commutador prob/temps · 4 pantalles pacient (sense prediccions, test de permisos) ·
5 contracte + ModelProvider (mock) · 6 esquema complet · 7 tots els endpoints ·
8 pantalles 1–6 · 9 stack · 10 pseudònims + bcrypt.

Pendent (MVP+): registre d'auditoria (punt 10), consentiment GDPR explícit (punt 10),
HTTPS en desplegament (punt 10), gràfic "predicció vs realitat" amb outcome real (3.3),
mapa de confiança per subgrups (3.3), providers rest/artifact/queue (5.4), PWA (9),
seed de dades de demo (punt "Consells d'ús").


## Model real: quines dades necessita (provider `artifact`)

El model (`models/proact/competing_6m.joblib`, l'únic que fa servir l'app) es va entrenar amb una fila per visita clínica i 24 variables. Perquè la predicció sigui fiable:

- **Visita:** els 12 ítems de l'ALSFRS-R (mínim els 3 bulbars), FVC % i pes. La subescala bulbar
  i el total es calculen dels ítems.
- **Fitxa del pacient:** data d'inici de símptomes i de diagnòstic, alçada, i les dates de PEG
  feta / VNI iniciada (a partir d'aleshores la predicció ja no s'aplica).
- **Entrades del pacient:** no són visites; només actualitzen el pes i l'FVC de l'última visita.

El que falti, el model ho substitueix per la mitjana de la població, i la resposta ho llista a
`confidence.reasons`. La resposta inclou el semàfor (`window`), els riscos competitius a 6
mesos (`competing`) i una franja de temps (`time_band`). No inventa interval de
confiança ni mediana de temps: `ci_low/ci_high` i `expected_time_to_peg_months` queden a `null`.
`feature_contributions` = punts de probabilitat de "PEG primer" (+ puja el risc);
`window_contributions` = què decanta VNI (+) o PEG (-) primer.

Tests del pas de dades: `backend/tests/test_artifact_data_flow.py` (pacient de prova DEMO-002).
