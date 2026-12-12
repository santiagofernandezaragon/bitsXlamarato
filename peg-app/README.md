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
  frontend/       React + TS + Vite + Tailwind
```
