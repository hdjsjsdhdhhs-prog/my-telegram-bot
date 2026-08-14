# Rassilka Vovsetyqi Bot

Async Telegram gateway for an online store, built with Python 3.13+, aiogram 3,
SQLAlchemy 2, Alembic, Pydantic v2, and structlog. PostgreSQL is the production
database; SQLite is supported for local development and tests.

## Architecture

- `app/core`: process configuration, logging, exceptions, and dependency composition.
- `app/database`: async engine, sessions, declarative base, and transaction scope.
- `app/models`: normalized users, runtime settings, generic events, and broadcasts.
- `app/repositories`: database-only reads and writes.
- `app/services`: independently testable business use cases.
- `app/bot`: aiogram handlers, middleware, structured callbacks, keyboards, and API adapters.
- `app/admin`, `app/subscription`, `app/broadcast`: feature routers and workers.
- `alembic`: deterministic schema migrations; no manual schema SQL is required.

Handlers contain transport orchestration only. User tracking middleware persists the
actor behind every user-originated update. Telegram network calls are performed outside
database transactions. The broadcast worker uses durable recipient snapshots and resumes
pending work after restart.

## Local installation

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
python -m app
```

Use Python 3.13 or newer. Before launch, replace all example values in `.env`.

## Configuration

Secrets and process infrastructure remain environment-driven:

- `BOT_TOKEN`: token from BotFather.
- `DATABASE_URL`: async SQLAlchemy URL, such as `postgresql+asyncpg://...`.
- `REDIS_URL`: optional; the current core does not require Redis.
- `ADMIN_IDS`: comma-separated Telegram IDs used for server-side authorization.
- `LOG_LEVEL`, `LOG_JSON`, broadcast limits, rate limits, FSM expiry, Telegram request
  timeout, feature flags, and polling behavior.

The following environment values seed the singleton `bot_settings` row on its first
read: `STORE_URL`, `SUPPORT_URL`, `SUBSCRIPTION_REQUIRED`,
`SUBSCRIPTION_CHANNEL_ID`, `SUBSCRIPTION_CHANNEL_URL`, `SUBSCRIPTION_MESSAGE`,
`WELCOME_MESSAGE`, `INFORMATION_MESSAGE`, and
`NEW_USER_NOTIFICATIONS_ENABLED`. `MINI_APP_URL` remains a backward-compatible fallback
for `STORE_URL`.

After initialization, database values are authoritative and environment changes do not
overwrite operator changes. The typed settings service supports safe updates for every
field. The protected admin panel can toggle mandatory subscription and new-user
notifications, change the subscription channel, store and support URLs, and preview and
confirm edits to welcome, information, and subscription messages. Important changes are
recorded as generic `SETTING_CHANGED` events. Store URLs and broadcast button URLs must
use HTTPS.

## Telegram setup

Set `SUBSCRIPTION_CHANNEL_ID` independently from the public channel URL. Use the numeric
ID (for example, `-1001234567890`) for private channels. Never derive it from the URL.
The bot must have channel permissions that allow `getChatMember`; otherwise verification
fails closed and the user sees a retryable error.

Accepted states are member, administrator, creator, and a restricted member whose
`is_member` flag is true. Left and kicked users do not pass. Telegram is checked live on
`/start` and every **Check subscription** callback; the stored state is analytics-only.

The main menu opens `STORE_URL` through Telegram `WebAppInfo` and also exposes persistent
support and information content. To record `MINI_APP_OPENED`, the external Mini App must
send the exact `store_opened` Web App data signal. Telegram does not provide the bot an
automatic update merely because an inline Web App button was opened.

Available commands are `/start`, `/help`, `/admin`, `/stats`, `/broadcast`, and `/cancel`.
`/broadcast optional text` opens or preloads the composer; it never sends immediately.
Admin commands and every admin callback are protected by the same server-side ID filter.

## Administrator panel

`/admin` opens the inline administrator dashboard:

- **Statistics** uses SQL aggregates for registrations, activity, starts, subscription
  observations, blocked users, and broadcasts.
- **Users** provides stable newest-first pagination, blocked-user pages, indexed search by
  Telegram ID, username, or first-name prefix, profiles, and bounded recent activity.
- **Settings** exposes the persistent runtime configuration described above. Multi-step
  edits remain in FSM storage until explicit confirmation.
- **Logs** pages through security-relevant generic events rather than a second audit table.
- **Broadcasts** provides composition, history, details, progress, cancellation of queued
  jobs, and aggregate delivery statistics.

All authorization is enforced by the server-side admin filter. Callback payloads are
namespaced `CallbackData` contracts and identifiers are validated before service calls.

## Broadcast composer

The composer supports text, photo, video, animation/GIF, and document messages. Telegram
media are stored as `file_id` references; the bot does not download them. Text uses HTML
as the single parse mode, and text/caption limits are validated before persistence.

Broadcasts may contain multiple rows of validated HTTPS URL buttons. Administrators can
add, edit, remove, and reorder buttons. Every composition must be sent as a real preview
to the administrator before the confirmation callback becomes valid. Confirmation creates
one durable broadcast and one immutable active-user recipient snapshot. The existing
worker then performs paced asynchronous delivery with bounded retries, permanent-failure
classification, blocked-user persistence, completion notification, and restart recovery.
The confirmation screen shows the current eligible-recipient count and a prominent
warning when it reaches `BROADCAST_LARGE_AUDIENCE_WARNING_THRESHOLD`. The definitive
snapshot is still created atomically only after confirmation, so the displayed count can
change if user eligibility changes before the administrator confirms.

Unconfirmed composer and settings drafts intentionally use isolated in-memory FSM storage,
expire after `FSM_STATE_TTL_SECONDS`, and are lost on restart; they are noncritical and
never create partial database records. Confirmed broadcasts are durable. Each Telegram
outcome is persisted before the next recipient, and cooperative shutdown stops between
recipients. Completed/cancelled jobs are terminal, and persisted recipient state prevents
a recovery pass from resending completed recipients.

## Database and migrations

```powershell
alembic current
alembic upgrade head
alembic downgrade -1
alembic check
```

Migration `0001_initial` contains the original user/broadcast foundation. Migration
`0002_user_settings_events` extends the existing user table and adds persistent settings
and generic indexed events. Migration `0003_admin_broadcasts` extends the same broadcast
and recipient tables with media composition, immutable button JSON, classified failures,
delivery counters, uniqueness protection, and admin-query indexes. Upgrade and downgrade
paths are SQLite-compatible; PostgreSQL remains the production target.

## Docker

Populate `.env`, then run:

```powershell
docker compose up --build
```

The bot container waits for PostgreSQL health and applies Alembic migrations before
polling. It runs as a non-root user, drops Linux capabilities, has a database readiness
probe, and receives a 45-second shutdown grace period. PostgreSQL is internal-only and
uses a persistent named volume. Use `docker compose --profile redis up --build` only when
an optional integration needs Redis; the current application does not require it.
`POSTGRES_PASSWORD` is required rather than defaulted. If it contains URL-reserved
characters, percent-encode them for the composed SQLAlchemy connection URL.

Long polling is the production transport in this repository. Run exactly one bot replica:
Telegram polling and the current in-process rate limiter are not designed for concurrent
replicas. Webhook support is intentionally not implemented.

## Production operations

The startup order is configuration, logging, Telegram session, async database engine,
typed services and persistent settings, dispatcher/middleware/router registration,
broadcast worker, then polling. aiogram handles `SIGINT`/`SIGTERM`; shutdown stops polling,
requests cooperative worker termination, closes the Telegram session, and disposes the
database engine. An in-flight Telegram call may run until
`TELEGRAM_REQUEST_TIMEOUT_SECONDS`, after which unfinished broadcast state remains
recoverable.

Run the dependency readiness probe directly with:

```powershell
python -m app.health
```

Exit code `0` means the configured database accepted a short `SELECT 1`; exit code `1`
means it did not. This polling-only service does not expose an HTTP port. Process liveness
is handled by Docker restart policy, while the probe represents database readiness and
does not expose diagnostics or credentials.

Abuse protection is per process. `RATE_LIMIT_USER_REQUESTS` covers all user updates within
`RATE_LIMIT_WINDOW_SECONDS`; `/start` and subscription checks use
`RATE_LIMIT_SENSITIVE_REQUESTS`; administrator commands and callbacks use
`RATE_LIMIT_ADMIN_REQUESTS`. Defaults are deliberately permissive and should be changed
from operational evidence, not guesswork.

Structured logs redact configured tokens and connection URLs, URL credentials,
credential-shaped bot tokens, and Telegram `initData`. Do not add user payloads or secrets
to log context. Production should use `LOG_JSON=true` and ship stdout to an access-controlled
log collector.

## Mini App security contract

`STORE_URL` must be HTTPS and is only a launch destination. The external Mini App backend
is not part of this repository and must independently validate the raw Telegram Web App
`initData` according to Telegram's current specification before making an authorization
decision. It must verify the hash with the bot-token-derived secret using constant-time
comparison, enforce an acceptable `auth_date` age and replay policy, and trust parsed user
data only after validation. Raw `initData` must never be logged.

The bot records `MINI_APP_OPENED` only after receiving the exact `store_opened` Web App data
signal. This is an analytics contract, not proof that the external store authenticated the
user. The store backend must not authorize a session from the launch URL or this event.

## Backup and recovery

Back up PostgreSQL using the deployment platform's supported consistent logical or
physical backup facility. Critical data includes users, runtime settings, events,
broadcasts, recipient snapshots, delivery attempts, and the Alembic version table. Keep
backups encrypted, access-controlled, retained according to policy, and stored separately
from the database host.

Regularly rehearse restoration into an isolated database, run `alembic current`, apply any
new migrations, and verify settings plus an unfinished broadcast before declaring the
backup usable. Never test restoration against the live database. Broadcast jobs left
`pending` or `running` resume from persisted recipient state after process restart.

## Controlled live acceptance

Before production launch, use a dedicated bot or controlled test users and verify `getMe`,
`/start`, first-user notification, repeat `/start`, menu buttons, subscription disabled and
enabled, `getChatMember`, admin denial/acceptance, and all supported broadcast media. Verify
the bot is a channel member with permission to inspect membership. Do not weaken the
fail-closed subscription policy when permissions are wrong.

For broadcast acceptance, temporarily use a database containing only the controlled test
audience. Exercise preview, displayed recipient count, confirmation, cancellation, retry,
blocked-user classification, completion statistics, and recovery. Never confirm a test
broadcast against an unreviewed production recipient snapshot.

## Known limitations

- Telegram delivery is at-least-once. A process failure after Telegram accepts one message
  but before its outcome commits can replay that single recipient; Telegram has no broadcast
  idempotency key. The worker commits before advancing to the next recipient.
- Polling, FSM storage, and rate limiting assume one process. Confirmed jobs are durable;
  unconfirmed drafts are intentionally ephemeral.
- The health probe verifies database connectivity, not Telegram API availability or the
  external Mini App backend.
- Mini App backend behavior, live channel permissions, BotFather configuration, and
  production infrastructure must be verified in their owning environments.

## Quality checks

```powershell
ruff check .
mypy app tests
pytest -q
python -m compileall -q app tests alembic
python -c "from app.core.config import Settings; from app.bot.router import create_router; create_router(Settings(bot_token='test', feature_subscription_gate=False))"
alembic upgrade head
alembic check
alembic downgrade -1
alembic upgrade head
```
