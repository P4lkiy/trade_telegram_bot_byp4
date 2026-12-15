# Trade Telegram Bot by P4

![CI](https://github.com/P4lkiy/trade_telegram_bot_byp4/actions/workflows/ci.yml/badge.svg)

Telegram storefront with a FastAPI API Gateway, separate customer and admin
bots, a Telegram Mini App, media storage, and an asynchronous notifications
worker.

The repository is currently configured for local development and cash-only
checkout. Production deployment still requires a public HTTPS domain, reverse
proxy, secret rotation, backups, and monitoring.

## Architecture

```text
Telegram
  -> Customer Bot / Admin Bot (aiogram)
  -> Telegram Mini App (React + Vite)
             |
             v
        API Gateway (FastAPI)
          |        |        |
       PostgreSQL Redis   Media Service -> Cloudflare R2
                              ^
                    Notifications Worker (ARQ)
```

Services are intentionally separated so bots, the API, media processing, and
background notifications can be deployed and scaled independently.

## Backend highlights

- Async FastAPI endpoints with typed Pydantic contracts and dependency-based
  authentication.
- PostgreSQL persistence with SQLAlchemy models, transactional order creation,
  stock reservation, and Alembic migrations.
- Redis-backed FSM state, rate limiting, idempotency, and ARQ notification jobs.
- Signed service-to-service requests between the bots and API Gateway.
- Telegram Webhook verification and Mini App `initData` validation at the API
  boundary.
- Encrypted delivery PII, cash-order status transitions, and retryable
  notification outbox processing.
- Dedicated media service with image limits, resizing, WebP conversion, and
  private R2 credentials.
- Isolated CI with dependency advisories, migration drift checks, integration
  services, full tests, linting, and a production Mini App build.

## Repository layout

| Path | Responsibility |
| --- | --- |
| `services/api_gateway` | FastAPI API, authentication, orders, catalog, migrations |
| `services/customer_bot` | Customer Telegram bot |
| `services/admin_bot` | Admin Telegram bot and FSM workflows |
| `services/media_service` | Image validation, resizing, WebP conversion, and R2 uploads |
| `services/notifications_worker` | ARQ worker for notification delivery and cleanup |
| `services/miniapp` | React/Vite Telegram Mini App |
| `docs` | Deployment, security, and Telegram integration notes |
| `.github/workflows/ci.yml` | Dependency checks, linting, tests, and Mini App build |

## Technology

- Python 3.12
- FastAPI, Pydantic Settings, SQLAlchemy, and Alembic
- aiogram 3.x for both Telegram bots
- PostgreSQL for durable data
- Redis for FSM state, rate limiting, and ARQ
- ARQ for background notifications
- React, TypeScript, Vite, and Node.js 24 for the Mini App
- Cloudflare R2 through the isolated media service

## Local setup

Requirements: Docker Desktop, Python 3.12, Node.js 24, and npm.

From the repository root:

```bash
cp .env.example .env
# Fill every required placeholder in .env with local development values.
docker compose up -d postgres redis
```

Create a virtual environment and install a service independently:

```bash
cd services/api_gateway
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
alembic upgrade head
```

Run the API:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Each bot and the media service has its own `pyproject.toml` and virtual
environment. Install them with the same `python -m pip install -e ".[dev]"`
pattern, then start the corresponding module from that service directory:

```bash
cd services/customer_bot && python -m app.main
cd services/admin_bot && python -m app.main
cd services/media_service && uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Run the notifications worker from its service directory:

```bash
cd services/notifications_worker
arq app.worker.WorkerSettings
```

Start the Mini App:

```bash
cd services/miniapp
npm ci
npm run dev
```

For a phone or Telegram preview, use a public HTTPS tunnel and the preview
build documented in [`services/miniapp/README.md`](services/miniapp/README.md).

## Checks

Run Python checks from the service directory:

```bash
python -m ruff format app tests
python -m ruff check app tests
python -m pytest
```

Run Mini App checks:

```bash
npm run lint
npm test
npm run build
```

GitHub Actions runs isolated dependency audits, linting, migrations, tests,
and the Mini App build on every push and pull request. CI uses test-only
configuration from `.github/ci/`; production secrets must never be committed.

## Security rules

- Never commit `.env`, Telegram tokens, R2 keys, database passwords, or signing
  secrets. Use `.env.example` only as a list of variable names.
- Keep R2 credentials inside `media_service`; the Mini App receives only public
  media URLs.
- Use HTTPS for Telegram webhooks and the Mini App in production.
- Keep webhook path secrets and Telegram webhook header secrets separate.
- Validate Telegram Mini App `initData` on the API, never in the browser alone.
- Keep admin bot requests signed and authorize admin Telegram IDs server-side.
- Keep PostgreSQL and Redis private; expose them only to application services.
- Use a reverse proxy with trusted proxy configuration before enabling client-IP
  rate limiting in production.
- Rotate all development credentials before deployment.

## Production checklist

Before launch, configure a domain and TLS, deploy the API and worker, run
Alembic migrations, set Telegram webhooks, configure R2 with a production
public media domain, enable backups and monitoring, and verify cash-order
status transitions and notification retries. Crypto Pay is not required for
the current cash-only flow.

## Further documentation

- [Mini App development and production notes](services/miniapp/README.md)
- [API Gateway production security](docs/api-gateway-production-security.md)
- [Architecture decisions](docs/architecture-decisions.md)
- [Telegram rich menus](docs/telegram-rich-menus.md)
- [CI details](docs/ci.md)
