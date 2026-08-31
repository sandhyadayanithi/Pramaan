1. Start the FastAPI backend

From the project root:
cd backend
python -m venv .venv

Activate the virtual environment:
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

Install the backend dependencies and start the API:
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

The API will be available at:

    API root: http://localhost:8000
    Swagger docs: http://localhost:8000/docs
    Device endpoint: POST http://localhost:8000/api/devices

2. Start the Next.js frontend

Open a second terminal from the project root:
cd frontend
npm install
npm run dev

Open http://localhost:3000.

The frontend proxies /api/* requests to http://localhost:8000 by default. To use another backend URL:
BACKEND_URL=http://localhost:8000 npm run dev
