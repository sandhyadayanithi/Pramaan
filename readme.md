# PRAMAAN

## Backend

### 1. Start the services

Redis holds external-device records and collected configurations. PostgreSQL holds the
standard device inventory — optional, the app falls back to a built-in catalog without it.

```bash
docker run -d --name pramaan-redis -p 6379:6379 redis:7-alpine

docker run -d --name pramaan-db -p 5432:5432 \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=pramaan postgres:16-alpine
```

Already created? Start them again with:

```bash
docker start pramaan-redis pramaan-db
```

### 2. Run the API

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Runs on http://localhost:8000 (docs at `/docs`). The startup log states whether Redis
connected. Optional environment variables:

```bash
REDIS_HOST=localhost REDIS_PORT=6379          # defaults
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/pramaan
ANTHROPIC_API_KEY=sk-...                      # omit to run the audit in mock mode
LOG_LEVEL=INFO
```

## Frontend

### 3. Run the web app

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. To point at another backend:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```
