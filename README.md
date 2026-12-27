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
- Automated testing using Pytest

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
│   ├── run_services.py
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

Activate on Windows:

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

Never commit `.env` or publish actual credentials.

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

Open a separate terminal and activate the virtual environment.

```bash
celery -A app.celery_worker.celery_app worker --loglevel=info --pool=solo
```

## API Documentation

When running locally, access Swagger:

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

Additional evaluation and customer support endpoints are available in Swagger.

## Running Tests

Run the automated test suite:

```bash
pytest -q
```

The local automated test suite has passed 133 tests.

## Load Simulation

The project includes a load simulation script:

```bash
python scripts/load_simulation.py
```

Use a dedicated test database and Redis instance for load testing. Avoid running simulations against production data.

## Deployment

### Production URLs

- **API:** https://tomato-live-qj0r.onrender.com
- **Swagger:** https://tomato-live-qj0r.onrender.com/docs

The application is deployed on Render.

Production configuration includes:

- Hosted PostgreSQL database
- Hosted Redis instance
- FastAPI application
- Celery background worker
- Environment-based configuration

The Render service starts both the API and Celery worker using:

```bash
python -m app.run_services
```

Configure secure environment variables for database access, Redis, authentication, and webhook verification.

## Security

- Keep credentials in environment variables.
- Never commit `.env` files.
- Use strong, unique JWT and webhook secrets.
- Verify payment webhook signatures.
- Apply authentication and authorization to protected endpoints.
- Use dedicated test resources for load testing.


## Testing Instructions and Test Accounts

### Running Tests

Activate the virtual environment and run:

```bash
pytest -q
```

The local automated test suite has passed 133 tests.

### API Testing

1. Start the application locally.
2. Open `/docs` to access Swagger UI.
3. Use the evaluation actor endpoint, when enabled, to generate test actors and authentication tokens.
4. Authenticate using the appropriate customer, restaurant, or rider token.
5. Test order creation, status transitions, payment processing, dispatch, rider offers, and tracking.

### Test Account Security

- Test actors and tokens should be generated dynamically.
- Do not store real passwords, JWT tokens, or secrets in the repository.
- Evaluation endpoints should only be enabled when required.
- Disable evaluation endpoints when testing is complete.

## AI Usage Log

AI tools were used as development assistants during the Tomato Live project.

Areas where AI assistance was used:

- Understanding backend architecture and implementation approaches.
- Debugging FastAPI, SQLAlchemy, Redis, and Celery integration issues.
- Reviewing authentication, authorization, and payment webhook logic.
- Assisting with automated test debugging and failure analysis.
- Improving project documentation and deployment instructions.

All generated suggestions were reviewed and tested by the developer. The final implementation, debugging decisions, integration, and verification were performed as part of the project development process.


## Project Status

- Backend implementation completed.
- Local automated tests: 133 passed.
- Production deployment: Live.
- Production API and health checks: Verified.
- Production payment webhook: Successfully processed a test payment.
- Production dispatch endpoint: Successfully queued a dispatch task.
- Production rider offer generation and acceptance: Pending verification.
- Production SSE tracking: Pending verification.

This project demonstrates real-time order management, asynchronous dispatch, payment verification, geolocation-based rider discovery, and live tracking.
