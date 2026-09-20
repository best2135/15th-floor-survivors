# Self-hosted evaluation deployment

> Audience: Operators evaluating 15th Floor for one private team.

15th Floor is an experimental alpha. This guide describes the deployment
boundary; it is not a production-readiness claim or a turnkey cloud stack. The
repository intentionally does not ship a provider-specific deployment template.

## Required topology

Run one FastAPI service and one built React application against PostgreSQL.
Serve both from one HTTPS site through a reverse proxy:

- `/api` routes to FastAPI;
- all other application routes serve the React build;
- the public origin is listed exactly in `ALLOWED_ORIGINS`;
- `SECURE_COOKIES=true`.

A same-origin deployment keeps strict browser sessions simple. Do not expose
PostgreSQL publicly. Each member runs T3 Code and Codex on their own computer;
those local services do not require public inbound ports.

## Build and migrate

Install locked dependencies and build the frontend:

```sh
uv sync --locked
cd frontend
npm ci
npm run build
```

Before starting a new application version, point `DATABASE_URL` at the target
PostgreSQL database and run:

```sh
uv run alembic upgrade head
```

Serve FastAPI with a supervised ASGI process suitable for the host and serve
`frontend/dist` through the HTTPS reverse proxy. Run migrations as a separate
release step so failures stop the deployment before application traffic moves.

## Configuration

Set these values in the host's secret and configuration system:

| Setting                   | Deployment requirement                                                |
| ------------------------- | --------------------------------------------------------------------- |
| `DATABASE_URL`            | Private PostgreSQL connection with TLS when crossing hosts            |
| `SETUP_KEY`               | One-time random bootstrap secret; remove after the coordinator exists |
| `PROVIDER_ENCRYPTION_KEY` | Stable random secret backed up separately from the database           |
| `SECURE_COOKIES`          | `true`                                                                |
| `ALLOWED_ORIGINS`         | JSON list containing only the deployed HTTPS origin                   |

The provider encryption key protects stored Linear and GitHub credentials. A
database restore without the matching key cannot recover them. Never place
secrets in the frontend build, repository, image layers, logs, or URLs.

## Operational minimum

Before inviting teammates:

1. Terminate TLS with a trusted certificate and redirect HTTP to HTTPS.
2. Restrict database and service network access.
3. Back up PostgreSQL and test a restore with the provider encryption key.
4. Centralize application logs without request bodies, cookies, credentials,
   invitation tokens, or private agent output.
5. Monitor API health, database capacity, migration failures, and provider
   errors.
6. Define manual account recovery because self-service password reset is not
   implemented.
7. Share invitation links privately; the application does not send email.
8. Run the relevant Linux CI checks and the real Windows checklist.

## Upgrade and rollback

Back up the database before upgrades. Review every Alembic migration and run it
once per environment. Roll application code back only when the previous version
is compatible with the migrated schema; otherwise restore through a tested
migration or database recovery plan.

Rotate a suspected provider token at its provider and reconnect it in the app.
Rotate `SETUP_KEY` freely before setup or remove it afterward. Rotate
`PROVIDER_ENCRYPTION_KEY` only with an explicit credential re-encryption plan;
changing it directly makes stored provider tokens unreadable.

## Current production gaps

Do not present the alpha as production-ready until the deployment has:

- managed identity or OAuth and a verified account-recovery channel;
- signed Windows installers;
- retention, monitoring, alerting, and incident-response procedures;
- verified backup restoration and secret rotation;
- completed hosted multi-computer, Codex, and Electron acceptance evidence.

See [SECURITY.md](../SECURITY.md) for vulnerability reporting and supported
versions.
