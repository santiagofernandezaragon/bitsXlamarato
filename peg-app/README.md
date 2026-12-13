# App PEG-ALS (Fase 1)

Projecte base segons `appspecs.md` (Fase 1): docker-compose amb PostgreSQL, backend
FastAPI + SQLAlchemy i frontend React + TS + Vite + Tailwind.

## Arrencar

```bash
cp .env.example .env        # i canvia la contrasenya
docker compose up --build
```

- Frontend: http://localhost:5173
- Backend: http://localhost:8000/health
- API docs: http://localhost:8000/docs

### Dades de demo

La base de dades comença buida, sense cap usuari. Amb l'app engegada, en un altre terminal:

```bash
docker compose exec backend python -m app.seed_demo
```

Crea tres usuaris (la contrasenya és el mateix nom: `admin`, `metge`, `pacient`) i dos pacients
**ficticis** amb tres visites i les seves prediccions: `DEMO-BULBAR` (risc de PEG alt) i
`DEMO-ESTABLE`. L'usuari `pacient` veu la fitxa de `DEMO-BULBAR`. Es pot repetir: el que ja
existeix no es toca. Per començar de zero (**esborra tota la base de dades**):
`docker compose down -v`. No ho facis servir amb pacients reals: les contrasenyes són públiques.

### Comptes

- **Pacient:** es registra sol («Crea'l aquí», a la pantalla d'entrada). No veu res fins que el metge
  el connecta: en crear la fitxa, hi posa l'usuari del pacient (o després, «Donar accés al pacient»).
- **Metge:** el crea l'administrador. Si s'equivoca d'usuari, «Desconnectar» desfà el vincle.

### Dades d'hospital (només l'administrador)

A la llista de pacients, «Dades d'hospital»: s'hi puja un CSV o XLSX de visites, es comprova quina columna és
cada variable (i es corregeix si cal), es valida el model de l'app amb aquells pacients i se'n pot entrenar un
d'ampliat. El fitxer no es desa, i el model que l'app fa servir no canvia: el nou va a `models/hospital/`
(dins del contenidor, es perd en reconstruir-lo: descarrega'l des de la pantalla).

- Fitxers ficticis per provar-ho: `python scripts/make_demo_hospital.py`, des de l'arrel del repo.
- Per entrenar amb PRO-ACT + hospital, posa `PROACT_DATA_DIR=/ruta/als/csv` a `.env`. Sense això, s'entrena
  només amb l'hospital.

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
mapa de confiança per subgrups (3.3), providers rest/artifact/queue (5.4), PWA (9).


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
