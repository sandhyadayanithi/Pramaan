# PRAMAAN

## 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

## 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

## 3. Open

```
http://localhost:3000
```
