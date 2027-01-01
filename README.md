# Tapsey

Tapsey is an evidence-led career workspace for finding jobs, understanding fit, managing applications, and preparing résumé-based materials. It combines a Next.js interface, a FastAPI API, and a Cloudflare chat agent. The product is under active development; the features below describe the current repository rather than a launch commitment.

The product name is **Tapsey**. The Python package, several API and environment names, and the GitHub repository still use `tal` for compatibility.

## What works today

| Area | Current behavior |
| --- | --- |
| Accounts | Password registration and sign-in, Google OAuth, cookie or bearer authentication, logout, and CSRF protection for browser mutations. |
| Career workspace | Chat conversations with titles, résumé attachments, and user-approved career memories. The chat agent can call scoped job-search and profile-summary tools. |
| Jobs | A shared catalogue of public ATS boards, user watchlists, scheduled scans, searchable postings, and résumé-based fit details. Supported board families are Greenhouse, Lever (including EU), Ashby, and Workable. |
| Résumés | Private upload and storage, text extraction, optional structured evidence extraction, evidence review and correction, and reusable Tapsey CV snapshots. |
| Evaluations | Job report cards, explicit optimization requests, approval, and private PDF export. The evaluation queue uses Celery and Redis. |
| Applications | Owner-scoped application records and status tracking. |

Tapsey does not submit applications on a user's behalf. Career memories provide chat context; reviewed résumé evidence is the source for fit and CV claims.

## Architecture

Tapsey uses a modular FastAPI backend with PostgreSQL as the system of record. The Next.js App Router provides the browser UI. A Cloudflare Worker fronts the production API container and hosts a per-conversation chat agent in a Durable Object. Redis and Celery handle evaluation and optional résumé evidence work; private documents and generated PDFs use R2-compatible object storage.

```mermaid
flowchart LR
    Browser[Browser] --> Web[Next.js frontend]
    Web -->|/backend/api/v1| Edge[Cloudflare Worker]
    Browser -->|/agents WebSocket| Edge
    Edge --> Chat[Chat Durable Object]
    Chat --> AI[OpenAI gpt-5.6-luna]
    Chat -->|scoped internal API calls| API[FastAPI]
    Edge --> Container[API container]
    Container --> API
    API --> DB[(PostgreSQL)]
    API --> Files[(Private R2 storage)]
    API --> Queue[(Redis)]
    Queue --> Jobs[Celery worker]
    Jobs --> DB
    Edge -->|scheduled scan| API
    API --> ATS[Public ATS feeds]
```

In local development, Next.js can proxy `/backend/*` directly to the FastAPI server. The chat Worker runs separately and connects to that local API. In production, Vercel serves Next.js, while the Cloudflare Worker routes API traffic to the container. Live chat WebSockets connect to the Worker host.

### Backend boundaries

- `src/tal/api/` assembles the `/api/v1` routes and health endpoint.
- `src/tal/features/` separates authentication, applications, conversations, jobs, memory, résumés, evaluations, matching, and skill normalization.
- `src/tal/db/` owns SQLAlchemy sessions; `migrations/` contains Alembic revisions.
- `src/tal/worker/` defines Celery tasks for evaluations and résumé processing.
- `cloudflare/worker.ts` contains the chat agent, production container routing, and scheduled job scan trigger.

Private records are queried through the authenticated user's ownership boundary. Shared job postings are collected independently of individual searches. Chat tools call narrow API endpoints; they do not receive direct database or storage access.

## Repository map

```text
.
├── frontend/             Next.js application and browser API client
├── src/tal/              FastAPI application and feature modules
├── cloudflare/           Worker, chat agent, and container routing
├── migrations/           Alembic schema revisions
├── tests/                Backend and worker tests
├── scripts/              Local environment helpers
├── compose.yaml          Local PostgreSQL and Redis
├── wrangler.jsonc        Production Worker configuration
├── wrangler.local.jsonc  Local chat Worker configuration
└── .github/workflows/     Backend CI and Worker deployment
```

The browser routes currently include `/chat`, `/jobs`, `/applications`, `/evaluations`, `/proofs`, `/memory`, and `/login`. The API serves OpenAPI documentation at `/docs` when running.

## Local development

### Prerequisites

- Python 3.12 or later and a virtual environment
- Node.js and npm
- Docker with Compose, or a reachable PostgreSQL 16 and Redis 7

### 1. Install dependencies

```bash
git clone https://github.com/rammohanrediee/TAL.git
cd TAL
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cd frontend && npm ci && cd ..
```

The repository directory is named `TAL` by the clone command; the application is Tapsey.

### 2. Configure local services

```bash
cp .env.example .env
docker compose up -d
alembic upgrade head
```

The example database URL matches the Compose PostgreSQL service on `localhost:5432`; Redis is on `localhost:6379`. Replace example secrets and provider credentials in `.env` before using integrations. If you already run PostgreSQL on port 5432, use `python scripts/configure_local_env.py` to set its connection URL and start only Redis with `docker compose up -d redis`. Do not commit `.env`.

### 3. Start the API and web app

In separate terminals from the repository root:

```bash
source .venv/bin/activate
uvicorn tal.main:app --reload
```

```bash
cd frontend
npm run dev
```

The API defaults to `http://127.0.0.1:8000`; Next.js defaults to `http://localhost:3000`. The frontend proxies `/backend/*` to the API. Basic authentication, tracking, and API routes can run without the chat Worker.

### 4. Enable chat and queued work when needed

For local chat, install the root Node dependencies and run the local Worker in another terminal. Put the required Worker secrets listed in `wrangler.local.jsonc` in a local `.dev.vars` file. Add `OPENAI_API_KEY` there so chat uses `gpt-5.6-luna`; without that key the Worker keeps the previous Workers AI fallback. Start Next.js with `TAL_CHAT_URL=http://127.0.0.1:8787 npm run dev` from `frontend/` so browser chat connects to that Worker:

```bash
npm ci
npx wrangler dev --config wrangler.local.jsonc
```

For evaluation jobs and optional asynchronous résumé evidence extraction, run a Celery worker with Redis available:

```bash
source .venv/bin/activate
celery -A tal.worker.celery_app:celery_app worker --loglevel=info
```

Résumé parsing and source-block storage work without an AI evidence provider. Configure `EVIDENCE_PROVIDER=openai` and `OPENAI_API_KEY` for `gpt-5.6-luna` evidence extraction. Set `TYPESAFE_API_KEY` to score recognized job requirements with TypeSafe Jev; without that key, fit and evaluation reports keep the deterministic skill matcher. See [`.env.example`](.env.example) for the available providers and required settings.

## Configuration and deployment

| Component | Main configuration |
| --- | --- |
| FastAPI | `.env` / `.env.local`, `src/tal/core/config.py` |
| Next.js | `TAL_API_URL` for `/backend/*`; `TAL_CHAT_URL` or `NEXT_PUBLIC_TAL_CHAT_URL` for chat |
| Cloudflare | `wrangler.jsonc`, Worker secrets, container and Durable Object bindings |
| Database | `DATABASE_URL`; use `DATABASE_URL_UNPOOLED` for migrations when the main URL uses a pooler |
| Storage | R2-compatible account, bucket, endpoint, and access credentials |

The **Deploy Cloudflare Worker** GitHub Actions workflow runs migrations and deploys the Worker on pushes to `main` or by manual dispatch. The frontend is a separate Vercel project with `frontend` as its root directory. The Worker workflow does not provision a Celery worker; deployments that use queued evaluations need one separately. Production secrets belong in GitHub Actions and Cloudflare, never in the repository. See [PRODUCTION.md](PRODUCTION.md) for release and operations guidance.

## Checks

From the repository root, with the Python environment active:

```bash
pytest
ruff check .
mypy
```

From `frontend/`:

```bash
npm run lint
npm run build
```

Backend CI runs the pytest suite on pull requests and pushes to `main`.

## Further reading

- [PRODUCT.md](PRODUCT.md) — product scope and user journeys
- [PROJECT_BLUEPRINT.md](PROJECT_BLUEPRINT.md) — delivery plan and product boundaries
- [ARCHITECTURE.md](ARCHITECTURE.md) — detailed current and target architecture
- [PRODUCTION.md](PRODUCTION.md) — deployment and operations
- [DESIGN.md](DESIGN.md) — interface design direction
- [AGENTS.md](AGENTS.md) — repository guidance for coding agents
