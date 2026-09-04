# Notifications Worker Production Access

The notifications worker must use a PostgreSQL role separate from the API role.
It reads and updates only `notification_outbox`; Alembic migrations remain owned
by the API deployment role.

Run the following as a PostgreSQL administrator after choosing a strong password:

```sql
CREATE ROLE notifications_worker LOGIN PASSWORD 'replace-with-a-unique-secret';
GRANT CONNECT ON DATABASE markjanebot TO notifications_worker;
GRANT USAGE ON SCHEMA public TO notifications_worker;
GRANT SELECT, UPDATE ON TABLE notification_outbox TO notifications_worker;
```

Set the production environment variable without committing it:

```text
NOTIFICATIONS_DATABASE_URL=postgresql://notifications_worker:replace-with-a-unique-secret@postgres:5432/markjanebot
```

`APP_ENV` values other than `dev` require this variable. Redis must not publish
a host port in production; use an internal network and an authenticated `rediss://`
URL.
