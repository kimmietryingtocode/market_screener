# API Contracts

All public endpoints are served by `backend/` FastAPI. JSON field names use `snake_case`.

## Authentication

### Register

`POST /api/v1/auth/register`

```json
{ "email": "demo@example.com", "password": "password123" }
```

Response `201`:

```json
{ "token": "<jwt>", "email": "demo@example.com", "display_name": null }
```

### Login

`POST /api/v1/auth/login`

Request is the same as register. Response:

```json
{ "token": "<jwt>", "email": "demo@example.com", "display_name": null }
```

### Google sign-in

`GET /api/v1/auth/google/config`

```json
{
  "enabled": true,
  "client_id": "123456789-example.apps.googleusercontent.com",
  "demo_enabled": true
}
```

The client ID is public OAuth configuration. No client secret is returned or
used by this sign-in flow.

`demo_enabled` reports whether `POST /api/v1/auth/demo` will work. The login
screen needs both facts before it can render, and this is the one request it
already makes, so the flag rides along rather than costing a second round trip.

`POST /api/v1/auth/demo`

No request body. Signs in to a shared demo account so a reviewer can look
around without registering or owning a Google account. Returns the same
`AuthResponse` shape as the other sign-in endpoints:

```json
{
  "token": "<jwt>",
  "email": "demo@example.com",
  "display_name": "Demo"
}
```

The credentials live in the API's environment (`DEMO_EMAIL`,
`DEMO_PASSWORD`) and are never sent to the browser, so the demo is not a
published password and rotating it needs no frontend change. The endpoint
goes through the same code path as `POST /api/v1/auth/login`, so it is
metered by the same rate limiter rather than being an unmetered way into the
API.

`404` when either variable is unset, so an environment that should not offer
a demo does not advertise one.

`POST /api/v1/auth/google`

The browser obtains `credential` from Google Identity Services. FastAPI verifies
its signature, audience, issuer, expiry, and verified email before issuing the
application JWT.

```json
{ "credential": "<google-id-token>" }
```

Response `200`:

```json
{
  "token": "<jwt>",
  "email": "demo@gmail.com",
  "display_name": "Demo Investor"
}
```

Protected endpoints send:

```text
Authorization: Bearer <jwt>
```

## Rankings

The current rankings feed is public because it contains no user-specific data.

`GET /api/v1/rankings?limit=20&sector=Technology&methodology_version=v1`

```json
[
  {
    "rank": 1,
    "ticker": "AAPL",
    "company_name": "Apple Inc.",
    "sector": "Technology",
    "score_date": "2026-09-20",
    "momentum_score": 91.0,
    "fundamental_score": 74.1,
    "composite_score": 84.2,
    "components": {},
    "methodology_version": "v1"
  }
]
```

## Backtests

### Create job

`POST /api/v1/backtests`

```json
{
  "start_date": "2023-01-01",
  "end_date": "2025-12-31",
  "benchmark": "SPY",
  "rebalance_frequency": "monthly",
  "number_of_stocks": 10,
  "momentum_weight": 0.6,
  "fundamental_weight": 0.4,
  "initial_capital": 100000
}
```

Response `202`:

```json
{ "backtest_id": 42, "status": "queued" }
```

### Get result

`GET /api/v1/backtests/{backtest_id}`

```json
{
  "backtest_id": 42,
  "status": "completed",
  "metrics": {
    "total_return": 0.684,
    "annualized_return": 0.187,
    "volatility": 0.214,
    "sharpe_ratio": 0.81,
    "max_drawdown": -0.196,
    "alpha_vs_benchmark": 0.043
  },
  "equity_curve": [
    {
      "date": "2023-01-03",
      "portfolio_value": 100000,
      "benchmark_value": 100000
    }
  ]
}
```

## AI explanation

`GET /api/v1/stocks/{ticker}/explanation`

```json
{
  "ticker": "AAPL",
  "score_date": "2026-09-20",
  "summary": "AAPL ranks highly because its momentum is strong and profitability is healthy.",
  "strengths": ["Strong relative strength", "Healthy operating margin"],
  "risks": ["Average volatility"],
  "model_name": "llm-model",
  "generated_at": "2026-09-20T12:30:00Z"
}
```

## Error shape

The current backend uses FastAPI's native error responses. Clients should use
the HTTP status and should not depend on the exact message text.

Validation or application error:

```json
{
  "detail": "holding weights must sum to 1.0, got 0.9000"
}
```

Request validation error:

```json
{
  "detail": [
    {
      "loc": ["body", "holdings"],
      "msg": "List should have at least 1 item after validation, not 0",
      "type": "too_short"
    }
  ]
}
```

Do not rename fields casually. Change this document and the Pydantic schemas together.
