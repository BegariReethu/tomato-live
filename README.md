# Tomato Live

A real-time food ordering, rider dispatch, and live tracking backend built with FastAPI, PostgreSQL, Redis, and Celery.

## Features

- JWT authentication and role-based access control
- Food order creation, status management, and cancellation
- Order idempotency and validation
- Secure payment webhook with HMAC signature verification
- Redis GEO-based nearby rider discovery
- Asynchronous rider dispatch using Celery
- Rider offer expiry and acceptance
- Rider capacity validation
- Server-Sent Events (SSE) for live order tracking
- AI-assisted customer support tools
- Automated tests using Pytest

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Cache and geolocation | Redis |
| Background tasks | Celery |
| Authentication | JWT |
| API documentation | OpenAPI / Swagger |
| Testing | Pytest |

## Project Structure

```text
tomato-live/
├── app/
│   ├── auth.py
│   ├── celery_worker.py
│   ├── database.py
│   ├── dispatch_tasks.py
│   ├── eval.py
│   ├── main.py
│   ├── models.py
│   ├── orders.py
│   ├── redis_client.py
│   ├── schemas.py
│   └── support.py
├── scripts/
│   └── load_simulation.py
├── tests/
├── .env.example
├── .gitignore
├── init_db.py
├── requirements.txt
└── README.md
```

## Requirements

- Python 3.10+
- PostgreSQL
- Redis
- Git

## Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/BegariReethu/tomato-live.git
cd tomato-live
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and configure your local database credentials and secret values.

```powershell
Copy-Item .env.example .env
```

Do not commit `.env` or publish actual credentials.

### 5. Start PostgreSQL and Redis

Ensure both services are running and your database is configured.

### 6. Initialize the database

```bash
python init_db.py
```

### 7. Start the API server

```bash
uvicorn app.main:app --reload
```

API base URL:

```text
http://127.0.0.1:8000
```

### 8. Start the Celery worker

In a separate terminal:

```bash
celery -A app.celery_worker.celery_app worker --loglevel=info --pool=solo
```

## API Documentation

When the API server is running, access the interactive Swagger documentation:

```text
http://127.0.0.1:8000/docs
```

## Main API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/orders` | Create an order |
| GET | `/api/orders/{order_id}` | Get order details |
| POST | `/api/orders/{order_id}/status` | Update order status |
| POST | `/api/orders/{order_id}/cancel` | Cancel an order |
| POST | `/api/orders/{order_id}/dispatch` | Dispatch an order |
| GET | `/api/orders/{order_id}/track` | Track an order using SSE |
| POST | `/api/riders/{rider_id}/location` | Update rider location |
| GET | `/api/riders/{rider_id}/offers` | Get rider offers |
| POST | `/api/riders/{rider_id}/offers/{offer_id}/accept` | Accept a rider offer |
| POST | `/api/payments/webhook` | Process payment webhook |

Additional evaluation and customer support endpoints are available in the API documentation.

## Running Tests

Run the automated test suite:

```bash
pytest -q
```

## Load Simulation

The project includes a load simulation script:

```bash
python scripts/load_simulation.py
```

Use a dedicated test database and Redis instance for load testing. Avoid running simulations against production data.

## Deployment

For deployment, configure:

- A hosted PostgreSQL database
- A Redis service
- The API application
- A Celery worker
- Secure environment variables

Configure the hosted database connection through `DATABASE_URL` and use strong, unique authentication and webhook secrets.

## Security

- Keep credentials in environment variables.
- Never commit `.env` files.
- Use strong JWT and webhook secrets.
- Verify payment webhook signatures.
- Use appropriate authentication and authorization for protected endpoints.

## Project Status

The automated test suite currently passes locally. Production deployment and live endpoint verification should be completed before considering the application production-ready.
