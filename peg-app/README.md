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

