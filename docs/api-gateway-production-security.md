# API Gateway Production Security

Set these values before deploying the API gateway:

```dotenv
APP_ENV=prod
PUBLIC_API_BASE_URL=https://api.example.com
ALLOWED_HOSTS=api.example.com
MINIAPP_ALLOWED_ORIGIN=https://miniapp.example.com
MINIAPP_ALLOWED_ADDITIONAL_ORIGINS=https://admin.example.com
MAX_REQUEST_BODY_BYTES=262144
RATE_LIMIT_ENABLED=true
REDIS_URL=redis://private-redis-host:6379/0
ADMIN_BOT_REQUEST_SIGNING_SECRET=<random-secret-at-least-32-characters>
CASH_ONLY_ENABLED=true
```

`ALLOWED_HOSTS` must contain the host from `PUBLIC_API_BASE_URL`. Every Mini App
origin must use HTTPS in production. Do not set either setting to `*`.

Redis must be reachable only from trusted application services. The API gateway
will refuse to start when rate limiting is enabled and Redis cannot be reached.
Set the same `ADMIN_BOT_REQUEST_SIGNING_SECRET` in the API gateway and Admin Bot,
but keep it separate from `ADMIN_BOT_INTERNAL_API_SECRET`. Generate it with
`python3 -c 'import secrets; print(secrets.token_urlsafe(48))'` and never expose
it to Mini App or logs. The Admin Bot signs each internal request; the API checks
the signed body, administrator allowlist, timestamp and a Redis-backed one-time
nonce. Keep both hosts' clocks synchronized. Production refuses to start without
the signing secret or cash-only mode. Cash-only mode rejects crypto checkout and
returns 404 from payment creation and payment webhooks.

Put the gateway behind an HTTPS reverse proxy and enforce the same request-size
limit there. For Nginx, use:

```nginx
client_max_body_size 256k;

location / {
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_pass http://api_gateway;
}
```

If Uvicorn receives traffic from a reverse proxy, start it with proxy headers
enabled and trust only that proxy IP address or network:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips=<reverse-proxy-ip-or-CIDR>
```

Never use `--forwarded-allow-ips=*`: an external caller could forge forwarding
headers and bypass IP-based throttling. The reverse proxy should be the only
publicly exposed service; PostgreSQL and Redis stay on private networks.
