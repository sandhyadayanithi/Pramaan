# PRAMAAN

## Backend

### 1. Start PRAMAAN's containers

The app talks only to its own Redis and PostgreSQL containers, defined in
`docker-compose.yml`. Their ports are non-default (`6380`, `5442`) so the app can never
attach to another project's Redis or database running on the same machine.

```bash
docker compose up -d          # from the project root
```

Check them, and stop them when you are done:

```bash
docker compose ps
docker compose down           # add -v to also delete the stored data
```

### 2. Run the API

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Runs on http://localhost:8000 (docs at `/docs`). On startup it creates any missing
tables and reports whether Redis connected:

```
INFO:  app.main - Database schema ready (devices, security_controls).
INFO:  app.main - Redis ready at localhost:6380 (db 0).
```

## Frontend

### 3. Run the web app

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.
