# RepoGuard AI

## Install (Windows PowerShell shown; Linux/macOS: `source .venv/bin/activate`)
```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
alembic upgrade head

cd ..\frontend
npm install
copy .env.example .env.local
```
## Start (two terminals)
```
cd backend && .venv\Scripts\activate && python -m app.main     # http://127.0.0.1:8000/api/health
cd frontend && npm run dev                                      # http://127.0.0.1:3000
```
## Test / build
```
cd backend && python -m pytest -q
cd frontend && npm run typecheck && npm run build
```
## Optional PostgreSQL + pgvector
`docker compose up -d db`, then set `REPOGUARD_DATABASE_URL=postgresql+psycopg://repoguard:repoguard@localhost:5432/repoguard` in `backend/.env` and run `alembic upgrade head`.
