# Architecture Decisions

This document records the main engineering decisions behind the Telegram
commerce platform and the trade-offs they introduce.

## 1. FastAPI as the API boundary

The API Gateway is built with FastAPI because the application is primarily
I/O-bound: Telegram updates, database queries, Redis operations, media calls,
and notification scheduling. Async endpoints keep these operations from
blocking the request loop, while Pydantic contracts make the public API
explicit and testable.

The API Gateway owns business rules and persistence. Bots do not access the
database directly.

## 2. PostgreSQL instead of SQLite

PostgreSQL is used as the durable source of truth because orders, stock
reservation, payments, and status transitions require transactions,
constraints, indexes, and concurrent access.

SQLite would be convenient for a prototype, but it would make production
concurrency and later migration harder. The system is still small enough for a
single PostgreSQL instance at the current scale.

## 3. Separate customer and admin bots

The customer bot and admin bot are independent aiogram services. This limits
the permissions of each bot, keeps customer and operator workflows separate,
and allows either bot to be restarted or deployed without taking down the API.

The API remains the authorization boundary. A Telegram user ID from a request
body is never treated as sufficient proof of administrative identity; internal
requests are authenticated and signed.

## 4. Redis for ephemeral state

Redis stores FSM state, short-lived sessions, rate-limit counters, idempotency
locks, and ARQ queues. PostgreSQL stores durable business data.

This separation prevents temporary interaction state from becoming part of the
order database and lets expired state be removed with TTLs. Redis persistence
and memory limits still need to be configured appropriately in production.

## 5. ARQ for notifications

Order notifications are delivered asynchronously through an outbox and an ARQ
worker. The API commits the business transaction first, then the worker retries
delivery independently.

This avoids making order creation depend on Telegram availability. Notification
delivery is intentionally at-least-once, so handlers must tolerate duplicate
delivery and the outbox records attempts and terminal failures.

## 6. Separate media service

Image uploads are isolated behind a media service. It validates file size,
pixel count, image dimensions, and output format before writing to Cloudflare
R2. R2 credentials never reach the API Gateway, bots, or Mini App.

The extra service adds one network hop, but it gives the storage credentials a
smaller blast radius and creates one place for image processing policy.

## 7. Telegram Webhooks in production

Development can use polling, but production uses HTTPS webhooks. Webhook URLs
contain a high-entropy path secret and requests also require Telegram's secret
header. The API verifies both before parsing updates.

This keeps Telegram update delivery stateless across service restarts and
avoids polling conflicts when more than one instance is running.

## 8. Cash-only checkout for the first release

The first release models cash orders and payment confirmation explicitly,
without making Crypto Pay a required dependency. This keeps the initial
business workflow testable and avoids coupling order completion to an external
payment provider.

Payment providers can be added behind the payment boundary later. Webhooks
must remain idempotent and must never be trusted as the only source of order
authorization.

## 9. Mini App authentication

The browser sends Telegram `initData` to the API. The API validates the Telegram
signature and freshness, then issues a short-lived application session. The
browser does not decide which Telegram user it represents and does not store
the session in persistent browser storage.

This keeps identity verification on the server and reduces the impact of a
stolen browser session.

## 10. CI as a release gate

GitHub Actions runs linting, tests, migration drift checks, dependency audits,
service integration checks, and the Mini App build. Dependencies are installed
from lockfiles or bounded project constraints, and third-party Actions are
pinned to commit SHAs.

The CI environment uses fake credentials and temporary PostgreSQL and Redis
services. Production secrets are never required by pull requests.

## Known trade-offs

- The services can be deployed independently, but local development requires
  more processes than a monolith.
- Redis is operationally important even though it does not hold durable order
  data; it needs monitoring and a recovery plan.
- The current browser-side catalog search is suitable for a small catalogue;
  server-side search should be added if the catalogue grows significantly.
- Cash-order workflows are deliberately simpler than a fully automated payment
  flow and require an operator confirmation step.
