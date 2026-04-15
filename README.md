# LinkedIn Warmup

Automated LinkedIn account warm-up system with human-like behavior simulation. Gradually increases account activity across profiles to build engagement history safely.

## Architecture

```
┌─────────────────┐     WebSocket      ┌──────────────────┐
│  React Dashboard │◄──────────────────►│  FastAPI Backend  │
│  (Vite + shadcn) │                    │  (Cloud/Railway)  │
└─────────────────┘                    └────────┬─────────┘
                                                │ WebSocket
                                                ▼
                                       ┌──────────────────┐
                                       │   Python Worker   │
                                       │  (Lubuntu Laptop) │
                                       │  Multilogin X +   │
                                       │  Playwright        │
                                       └──────────────────┘
```

**Three-tier system:**
- **Frontend**: React 19 + Vite + shadcn/ui + Tailwind CSS + React Query + Recharts
- **Backend**: FastAPI + PostgreSQL + SQLAlchemy (async) + APScheduler + WebSocket
- **Worker**: Python + Playwright + Multilogin X, runs on a local machine with a display

## Features

- Multi-account management with per-profile warmup settings
- Human-like behavior engine with seeded RNG for deterministic but varied actions
- Bezier-curve mouse movements, chunked scrolling, reading pauses
- Warmup ramp: gradually increases activity over 4 weeks
- Real-time dashboard with WebSocket updates
- Job scheduling with APScheduler (timezone-aware, skip days, session distribution)
- Login detection and automatic pause on logout
- Email alerts via Resend for critical events
- Mock mode for development without Multilogin/browser

## Local Development

### Prerequisites
- Python 3.11+
- Node.js 18+
- Docker (for PostgreSQL)

### 1. Start PostgreSQL
```bash
docker compose up -d
```

### 2. Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
alembic upgrade head
python run.py
```
Backend runs at http://localhost:8000

### 3. Frontend
```bash
cd frontend
npm install
npm run dev
```
Frontend runs at http://localhost:5173

### 4. Worker (Mock Mode)
```bash
cd worker
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # MOCK_MODE=true by default
python -m worker.main
```

## Railway Deployment

Create a Railway project with 3 services:

1. **PostgreSQL** — Add from Railway's database marketplace
2. **Backend** — Root directory: `/backend`
3. **Frontend** — Root directory: `/frontend`

### Backend Environment Variables
| Variable | Description | Required |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection (auto-set by Railway) | Yes |
| `WORKER_SECRET_TOKEN` | UUID token for worker auth | Yes |
| `FRONTEND_URL` | Frontend URL for CORS | Yes |
| `SECRET_KEY` | Encryption key for settings | Yes |
| `RESEND_API_KEY` | Resend API key for email alerts | No |
| `ALERT_EMAIL` | Alert notification email | No |

### Frontend Environment Variables
| Variable | Description | Required |
|---|---|---|
| `VITE_API_URL` | Backend URL | Yes |

## Worker Setup (Lubuntu)

```bash
cd worker
chmod +x setup_lubuntu.sh
./setup_lubuntu.sh
```

Create `.env` and start:
```bash
sudo systemctl enable --now warmup-worker
```

## Project Structure

```
├── backend/           FastAPI + PostgreSQL
│   ├── app/api/       REST + WebSocket endpoints
│   ├── app/models/    SQLAlchemy models
│   ├── app/services/  Scheduler, email
│   └── alembic/       Database migrations
├── frontend/          React + Vite + shadcn/ui
│   └── src/pages/     Dashboard, Accounts, Jobs, Notifications, Settings
├── worker/            Python automation worker
│   └── worker/actions/  Scroll, Like, ViewProfile
└── docker-compose.yml
```
