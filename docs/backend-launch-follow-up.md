# Backend Launch Follow-Up

Saved on 2026-10-02. Backend work is deferred while the VEYRO frontend is restyled.

## Agreed Scope

- Cash payments only. Crypto Pay is not part of the launch scope.
- Age verification is handled offline by the administrator.
- Pre-binding an access code to a Telegram user ID is not required.
- Existing API contracts and backend behavior stay unchanged during the redesign.

## Work Already Completed

- Admin bot requests are signed using a separate HMAC key, timestamp, and nonce.
- The API verifies the signature, administrator allowlist, and replay protection.
- Cash-only mode rejects online payment creation and crypto checkout.
- Latest backend security commit recorded in the conversation: `3f46e06`.

## Required Before Public Launch

1. Deploy the API, both bots, notification worker, media service, and built Mini App
   as persistent services with automatic restart. Current Compose covers PostgreSQL
   and Redis only.
2. Configure the production reverse proxy, trusted proxy addresses, HTTPS, and real
   client IP handling for rate limits. Keep PostgreSQL, Redis, and internal services
   inaccessible from the public Internet.
3. Configure `APP_ENV=prod`, cash-only mode, production secrets, permanent URLs,
   allowed origins/hosts, and frontend API routing. Use a dedicated database role
   and `NOTIFICATIONS_DATABASE_URL` for the notification worker. Apply migrations.
4. Register both Telegram webhooks using `setWebhook` and inspect `getWebhookInfo`.
   The existing CLI builds the payload; it does not register the webhook itself.
   Development polling startup can delete webhooks, so switch modes first.
5. Set up PostgreSQL backups and rehearse restoration into a separate database.
6. Run an end-to-end acceptance test on the deployed environment: access code,
   catalog, images, cart, cash checkout, admin notification, order acceptance,
   payment confirmation, and customer notification. Verify restart/retry behavior
   and expose useful health checks and failure logs.

## Existing Notes

- `docs/api-gateway-production-security.md`
- `docs/notifications-worker-production.md`
