# PulseNotify

A flight price monitoring backend. Users set price-threshold alerts for routes; a Celery Beat scheduler checks prices every 60 seconds and fires async notifications when a threshold is met.

**Stack:** Django 4.2 · Django REST Framework · SimpleJWT · Celery 5 · Redis 7 · PostgreSQL

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Environment Variables](#environment-variables)
- [Running the Project](#running-the-project)
- [API Reference](#api-reference)
- [Authentication](#authentication)
- [Mock Price Feed](#mock-price-feed)
- [Admin Access](#admin-access)
- [Data Models](#data-models)
- [Architecture](#architecture)
- [Testing](#testing)
- [Postman Collection](#postman-collection)

---

## Prerequisites

| Tool | Version | Notes |
|------|---------|-------|
| Python | 3.10+ | psycopg3 requires 3.10+; tested on 3.14 |
| PostgreSQL | 15+ | Local install **or** Docker |
| Docker | any | Used for Redis only (Celery broker) |
| Redis | 7 | Provided via Docker Compose |

Install Python dependencies:

```bash
pip install -r requirements.txt
```

---

## Quick Start

### 1. Start infrastructure (Redis via Docker)

```bash
docker-compose up -d
```

This starts:
- **Redis** on `localhost:6379` — Celery broker

> PostgreSQL must be available locally. The Docker Compose file also defines a `db` service (port 5433) but the default `.env` points to a local PostgreSQL on port 5432. Use whichever fits your environment — just keep `.env` in sync.

### 2. Create the database and user

Connect to your PostgreSQL instance and run:

```sql
CREATE USER pulse WITH PASSWORD 'pulse';
ALTER USER pulse CREATEDB;
CREATE DATABASE pulsenotify OWNER pulse;
```

### 3. Copy and configure `.env`

```bash
cp .env.example .env   # if provided, otherwise create it manually
```

See [Environment Variables](#environment-variables) for the full list.

### 4. Apply migrations

```bash
python manage.py migrate
```

### 5. Run the three processes

Open **three separate terminals** — all must be running simultaneously for the full system to work:

```bash
# Terminal 1 — Django API server
python manage.py runserver

# Terminal 2 — Celery worker (executes send_notification tasks)
celery -A pulsenotify worker --loglevel=info

# Terminal 3 — Celery Beat scheduler (fires check_prices every 60 s)
celery -A pulsenotify beat --loglevel=info
```

---

## Environment Variables

Create a `.env` file in the project root:

```env
SECRET_KEY=django-insecure-change-me-in-production-use-long-random-string
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=pulsenotify
DB_USER=pulse
DB_PASSWORD=pulse
DB_HOST=localhost
DB_PORT=5432

CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

DJANGO_SETTINGS_MODULE=pulsenotify.settings.local
```

For production, set `DJANGO_SETTINGS_MODULE=pulsenotify.settings.production`, `DEBUG=False`, and use strong secrets.

---

## Running the Project

### Settings layout

```
pulsenotify/settings/
    base.py        # Celery config, JWT, INSTALLED_APPS — shared across environments
    local.py       # DEBUG=True, reads DB creds from .env
    production.py  # DEBUG=False, no defaults (all values must be in env)
```

`DJANGO_SETTINGS_MODULE` in `.env` controls which settings file is loaded.

### Common commands

```bash
python manage.py makemigrations
python manage.py migrate
python manage.py test                                        # run all 25 tests
python manage.py test pulse.tests.PriceThresholdTest        # run a single test class
python manage.py createsuperuser                            # Django admin access
```

---

## API Reference

Base URL: `http://localhost:8000/api/`

### Auth

#### `POST /api/auth/register/`

Create a new user account. Returns a JWT access token.

**Request**
```json
{
  "username": "alice",
  "password": "securepass",
  "email": "alice@example.com"
}
```

**Response `201`**
```json
{
  "username": "alice",
  "access": "<JWT>",
  "role": "user"
}
```

> `role` always defaults to `user`. It is not accepted from the request body.

**Errors**
- `400` — missing username/password, or username already taken

---

#### `POST /api/auth/login/`

Authenticate and receive a JWT token.

**Request**
```json
{
  "username": "alice",
  "password": "securepass"
}
```

**Response `200`**
```json
{
  "username": "alice",
  "access": "<JWT>"
}
```

**Errors**
- `401` — invalid credentials

---

### Alerts

All alert endpoints require `Authorization: Bearer <JWT>` header.

#### `POST /api/alerts/`

Create a price alert for a route.

**Request**
```json
{
  "origin": "DEL",
  "destination": "BOM",
  "threshold_price": "5000.00"
}
```

**Response `201`**
```json
{
  "id": 1,
  "origin": "DEL",
  "destination": "BOM",
  "threshold_price": "5000.00",
  "status": "active",
  "created_at": "2026-07-04T10:00:00Z"
}
```

**Errors**
- `401` — missing or invalid token

---

#### `GET /api/alerts/`

List all alerts belonging to the authenticated user.

**Response `200`**
```json
[
  {
    "id": 1,
    "origin": "DEL",
    "destination": "BOM",
    "threshold_price": "5000.00",
    "status": "active",
    "created_at": "2026-07-04T10:00:00Z"
  }
]
```

> Only the requesting user's own alerts are returned — never other users'.

---

#### `DELETE /api/alerts/<id>/`

Deactivate an alert. Does **not** hard-delete the row — sets `status` to `inactive`.

**Response `200`**
```json
{ "status": "inactive" }
```

**Errors**
- `404` — alert not found, or belongs to another user (same response to avoid leaking existence)

---

### Mock Price Feed

#### `GET /api/flights/price/?route=<ORIGIN-DESTINATION>`

Internal endpoint called by the Celery scheduler. Returns a random price within the route's configured range.

**Supported routes:**

| Route | Price Range (₹) |
|-------|----------------|
| `DEL-BOM` | 3,000 – 7,000 |
| `BLR-HYD` | 1,500 – 4,000 |
| `DEL-BLR` | 4,000 – 9,000 |
| `BOM-GOA` | 2,000 – 5,000 |

**Response `200`**
```json
{ "route": "DEL-BOM", "price": 4521 }
```

**Errors**
- `404` — unrecognised route string

---

### Admin

#### `GET /api/admin/summary/`

Aggregated statistics across all users. Requires a JWT from a user with `role: admin`.

**Response `200`**
```json
{
  "total_alerts": 10,
  "active_alerts": 6,
  "triggered_alerts": 3,
  "total_notifications": 3,
  "top_routes": [
    { "route": "DEL-BOM", "alert_count": 5 },
    { "route": "DEL-BLR", "alert_count": 3 }
  ]
}
```

**Errors**
- `401` — no token
- `403` — authenticated but not an admin

---

## Authentication

All protected endpoints use **JWT Bearer tokens**.

Include the token from `/api/auth/register/` or `/api/auth/login/` in the `Authorization` header:

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

Token lifetime:
- **Access token:** 1 day
- **Refresh token:** 7 days (available if you call SimpleJWT's `/api/token/refresh/`)

---

## Mock Price Feed

The Celery `check_prices` task hits `GET /api/flights/price/?route=<route>` on the local server every 60 seconds. When the returned price is at or below a user's `threshold_price`, it queues a `send_notification` task.

`send_notification` (executed by the Celery worker):
1. Creates a `NotificationLog` row with the triggered price and a message.
2. Sets the alert `status` to `triggered` so it doesn't fire again.

---

## Admin Access

By default all registered users have `role: user`. To promote a user to admin:

```bash
python manage.py shell -c "
from django.contrib.auth.models import User
from pulse.models import UserProfile
u = User.objects.get(username='alice')
u.profile.role = UserProfile.Role.ADMIN
u.profile.save()
print('done')
"
```

Then log in again to get a fresh token — the new token will pass the `IsAdminUser` permission check on `GET /api/admin/summary/`.

---

## Data Models

### UserProfile

Auto-created via a `post_save` signal whenever a `User` is created.

| Field | Type | Notes |
|-------|------|-------|
| `user` | OneToOne → User | |
| `role` | `admin` / `user` | Default: `user` |
| `created_at` | datetime | |

### PriceAlert

| Field | Type | Notes |
|-------|------|-------|
| `user` | FK → User | Set from JWT, never from request body |
| `origin` | str (10) | e.g. `DEL` |
| `destination` | str (10) | e.g. `BOM` |
| `threshold_price` | decimal | Alert fires when price ≤ this |
| `status` | `active` / `inactive` / `triggered` | DELETE sets to `inactive`; Celery sets to `triggered` |
| `created_at` | datetime | |

### NotificationLog

| Field | Type | Notes |
|-------|------|-------|
| `alert` | FK → PriceAlert | |
| `triggered_price` | decimal | Actual price at trigger time |
| `message` | text | Human-readable description |
| `notified_at` | datetime | |

---

## Architecture

```
┌─────────────────────────────────────────────┐
│  Client (Postman / frontend)                │
│  POST /api/auth/register|login              │
│  POST|GET|DELETE /api/alerts/               │
└────────────────────┬────────────────────────┘
                     │ HTTP
┌────────────────────▼────────────────────────┐
│  Django + DRF  (manage.py runserver)        │
│  pulse/views.py  pulse/urls.py              │
│  JWT auth via SimpleJWT                     │
└────────────┬──────────────┬─────────────────┘
             │              │
     DB reads/writes   GET /api/flights/price/
             │          (internal Celery call)
┌────────────▼──────┐  ┌────────────────────────┐
│  PostgreSQL        │  │  Celery Beat (60s)      │
│  UserProfile       │  │  check_prices task      │
│  PriceAlert        │  │  → send_notification    │
│  NotificationLog   │  │    .delay() → Redis     │
└────────────────────┘  └────────┬───────────────┘
                                  │
                         ┌────────▼───────────────┐
                         │  Redis (Docker)         │
                         │  Task broker + backend  │
                         └────────┬───────────────┘
                                  │
                         ┌────────▼───────────────┐
                         │  Celery Worker          │
                         │  send_notification task │
                         │  → writes NotificationLog│
                         │  → sets alert TRIGGERED  │
                         └────────────────────────┘
```

**Key design decisions:**
- `send_notification` is always dispatched with `.delay()` — `check_prices` never waits for it.
- DELETE on an alert sets `status=inactive` and never hard-deletes rows (preserves audit trail).
- Ownership mismatch on DELETE returns `404`, not `403` — to avoid revealing that another user's alert exists.
- Admin summary uses `aggregate()` and `annotate()` — no Python-level loops for counting.

---

## Testing

```bash
python manage.py test
```

25 tests across 9 test classes:

| Class | What it covers |
|-------|---------------|
| `UserProfileSignalTest` | Auto-create `UserProfile` on user creation |
| `RegisterViewTest` | Register success, duplicate username, role default |
| `LoginViewTest` | Valid login, wrong password |
| `PriceAlertEndpointTest` | Create, list, deactivate; auth guards |
| `FlightPriceFeedTest` | Valid routes, invalid route, price ranges |
| `AdminSummaryViewTest` | Aggregate counts, permission enforcement |
| `PriceThresholdTest` | `send_notification` fires when price ≤ threshold |
| `NotificationLogTest` | Log row is created with correct message |
| `AlertScopingTest` | Users only see their own alerts |

Run a single class:

```bash
python manage.py test pulse.tests.PriceThresholdTest
```

> The test runner creates and destroys a temporary database — the `pulse` DB user needs `CREATEDB` privilege (`ALTER USER pulse CREATEDB;`).

---

## Postman Collection

Import `postman_collection.json` into Postman. It covers all 13 spec scenarios in four folders:

| Folder | Scenarios |
|--------|-----------|
| Auth | Register (201), duplicate username (400), login (200), wrong password (401) |
| Alerts | No token (401), valid token (201), list (200), deactivate (200 → inactive) |
| Mock Price Feed | Valid route (200 + price), invalid route (404) |
| Admin | Regular user (403), admin token (200 + stats), verify NotificationLog |

**How to use:**

1. Import the file into Postman.
2. Run requests **in order** (1 → 13) — test scripts automatically save `access_token` and `alert_id` as collection variables.
3. For scenario 12 (admin summary), promote a user to admin first (see [Admin Access](#admin-access)), then log in again and copy the token into the `admin_token` collection variable.
4. For scenario 13, make sure the Celery worker and Beat scheduler are running, create an alert with a high threshold, and wait ~60 seconds for the Beat cycle to fire.
