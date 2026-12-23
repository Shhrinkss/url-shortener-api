# URL Shortener API

A small URL shortener built with FastAPI and SQLite. You give it a long
URL, it gives you back a short code; visiting the short link redirects
you to the original page, and every visit is counted so you can check
basic click stats.

I'm a second-year BCA student, and I built this to practise designing a
real API end to end — validation, status codes, a database, rate
limiting and tests — instead of only writing single-file scripts. It is
a learning project, so some choices are deliberately simple, and I've
noted the trade-offs below.

## Features

- **Shorten URLs** — `POST /shorten` returns a random 6-character
  base62 code (letters + digits).
- **Custom aliases** — pick your own code, e.g. `my-blog`
  (3–32 characters: letters, numbers, `-`, `_`). Taken aliases return
  `409 Conflict`; reserved words like `health` are rejected.
- **Link expiry** — optionally set `expires_in_days`. Expired links
  return `410 Gone` instead of redirecting.
- **Redirects** — `GET /{code}` replies `307` to the original URL,
  `404` for unknown codes.
- **Click analytics** — `GET /stats/{code}` returns click count,
  creation time, expiry, whether the link has expired, and the last
  click time. Each click is also stored as an event row.
- **Rate limiting** — `POST /shorten` is limited per client IP
  (default: 30 requests per 60 seconds), returning `429` with a
  `Retry-After` header when exceeded.
- **Validation** — only `http://` / `https://` URLs with a real host
  are accepted; invalid input returns `422`.
- **Health check** — `GET /health` returns `{"status": "ok"}`.
- **Tests** — pytest suite covering the API, base62 helpers and the
  rate limiter, using a temporary database per test.

## Tech stack

- **Python 3.12**
- **FastAPI** — API framework (with automatic docs at `/docs`)
- **Pydantic** — request/response validation
- **SQLite** via the standard-library `sqlite3` module — no ORM, so
  the SQL stays visible
- **Uvicorn** — ASGI server
- **pytest** + FastAPI `TestClient` (httpx) — tests

## Setup

```bash
git clone <this-repo-url>
cd url-shortener-api

python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

Optional configuration through environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `URL_SHORTENER_DB_PATH` | `urls.db` | SQLite database file path |
| `RATE_LIMIT_MAX` | `30` | Max `POST /shorten` requests per IP per window (`0` disables) |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate-limit window length in seconds |

## Usage

Start the server:

```bash
uvicorn src.main:app --reload
```

Then open <http://127.0.0.1:8000/docs> for the interactive API docs, or
use curl:

Create a short link:

```bash
curl -X POST http://127.0.0.1:8000/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/some/very/long/page"}'
```

```json
{
  "code": "aB3x9K",
  "short_url": "http://127.0.0.1:8000/aB3x9K",
  "original_url": "https://example.com/some/very/long/page",
  "created_at": "2026-01-01T10:00:00+00:00",
  "expires_at": null
}
```

Create one with a custom alias and a 7-day expiry:

```bash
curl -X POST http://127.0.0.1:8000/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/my/post", "custom_alias": "my-post", "expires_in_days": 7}'
```

Visit the short link (redirects to the original URL):

```bash
curl -i http://127.0.0.1:8000/my-post
# HTTP/1.1 307 Temporary Redirect
# location: https://example.com/my/post
```

Check its stats:

```bash
curl http://127.0.0.1:8000/stats/my-post
```

```json
{
  "code": "my-post",
  "original_url": "https://example.com/my/post",
  "clicks": 1,
  "created_at": "2026-01-01T10:00:00+00:00",
  "expires_at": "2026-01-08T10:00:00+00:00",
  "is_expired": false,
  "last_clicked_at": "2026-01-01T10:05:00+00:00"
}
```

Run the tests:

```bash
python -m pytest -q
```

## Project structure

```
url-shortener-api/
├── README.md
├── requirements.txt
├── LICENSE
├── .gitignore
├── src/
│   ├── __init__.py
│   ├── main.py        # FastAPI app factory and routes
│   ├── database.py    # SQLite schema + queries (stdlib sqlite3)
│   ├── schemas.py     # Pydantic request/response models + validation
│   ├── shortener.py   # Base62 encode/decode, code generation, alias rules
│   └── rate_limit.py  # In-memory sliding-window rate limiter
└── tests/
    ├── conftest.py        # Temp-database TestClient fixtures
    ├── test_api.py        # Endpoint behaviour (201/307/404/409/410/422/429)
    ├── test_shortener.py  # Base62 and alias unit tests
    └── test_rate_limit.py # Rate limiter unit tests with a fake clock
```

## Interview talking points

Things I can explain about this project, and the reasoning behind them:

- **Base62 encoding** — Short codes use 62 symbols (`0-9`, `a-z`,
  `A-Z`), so each character carries more information than a decimal
  digit. A 6-character code has 62⁶ ≈ 56.8 billion possibilities,
  which is far more than this project will ever need. `shortener.py`
  includes `encode_base62` / `decode_base62` to show the maths. The
  API itself generates codes randomly with `secrets.choice` instead of
  encoding an auto-increment ID, because sequential codes would let
  anyone guess other people's links by changing one character.
- **Collision handling** — Random codes can, in principle, collide.
  The `code` column has a `UNIQUE` constraint, so the database is the
  final authority: if an insert raises `IntegrityError`, the API
  retries with a fresh code (up to 10 attempts, growing to 7
  characters if collisions keep happening). For a *custom alias* the
  same error means something different — the user asked for that exact
  name — so it returns `409 Conflict` instead of silently changing it.
- **Expiry** — Expiry is stored as a UTC timestamp and checked at
  redirect time. Expired links return `410 Gone` (the link existed,
  but is intentionally no longer available) rather than `404`, and
  stats still work so the owner can see the final click count. Rows
  are not deleted automatically; a cleanup job could remove them
  later if the table grew.
- **Analytics design** — There are two tables: `links` (one row per
  code, with a `clicks` counter for fast stats reads) and
  `click_events` (one row per redirect, with a timestamp). Both are
  updated in one transaction so they cannot disagree. The counter
  makes `GET /stats/{code}` a single-row lookup, while the event rows
  leave room for richer analytics later, like clicks per day, without
  a schema change.
- **Rate limiting trade-offs** — The limiter is a sliding window per
  client IP: it keeps recent request timestamps, drops the ones older
  than the window, and blocks with `429` + `Retry-After` when the
  limit is reached. It is simple and has no extra dependencies, but
  it lives in one process's memory — it resets on restart and would
  not be shared between multiple server instances. It also trusts the
  direct client IP, so behind a proxy I would need to handle
  `X-Forwarded-For` carefully. A production version would move this
  to Redis or an API gateway.
- **How it would scale** — First steps: swap SQLite for PostgreSQL
  (SQLite is fine for one small server but serialises writers), add a
  cache (e.g. Redis) for hot redirects since reads vastly outnumber
  writes, move rate limiting to Redis, and run multiple app instances
  behind a load balancer. Click events could be written to a queue
  and processed asynchronously so redirects stay fast. Longer codes
  or a bigger alphabet would extend the code space if needed.

## Author

**Rinku Kumawat** — second-year BCA student at Avantika University,
Ujjain. Built as a learning project to practise backend API design
with FastAPI.
