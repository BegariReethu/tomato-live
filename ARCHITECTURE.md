# Tomato Live — System Architecture

## 1. Overview

Tomato Live is a real-time food ordering, rider dispatch, and delivery tracking backend built using FastAPI, PostgreSQL, Redis, and Celery.

The system supports customer order creation, restaurant order management, payment verification, geographical rider discovery, asynchronous dispatch, rider assignment, and live order tracking.

The application uses PostgreSQL for persistent data storage, Redis for caching, geographical rider discovery and task messaging, and Celery for asynchronous background processing.

## 2. Technology Architecture

| Layer | Technology | Responsibility |
|---|---|---|
| API | FastAPI | HTTP endpoints and request handling |
| Authentication | JWT | Identity verification and role-based authorization |
| Database | PostgreSQL | Persistent application data |
| ORM | SQLAlchemy | Database operations and data management |
| Geolocation | Redis GEO | Nearby rider discovery |
| Background processing | Celery | Asynchronous dispatch tasks |
| Message broker | Redis | Celery task communication |
| Tracking | Server-Sent Events (SSE) | Live order tracking updates |
| Payment security | HMAC-SHA256 | Payment webhook signature verification |
| Testing | Pytest | Automated testing |
| Deployment | Render | Production hosting |

## 3. Architecture Diagram

The following diagram illustrates the major application components and their interactions.

```mermaid
flowchart TD
    C[Customer] -->|Create Order| API[FastAPI Application]
    R[Restaurant] -->|Update Order Status| API
    D[Rider] -->|Location Updates| API

    API --> AUTH[JWT Authentication]
    API --> DB[(PostgreSQL)]

    API -->|Store Rider Location| REDIS[(Redis)]
    API -->|Queue Dispatch Task| BROKER[Redis Task Broker]

    API --> PAY[Payment Webhook]
    PAY -->|Verify Signature and Record Payment| DB

    BROKER --> WORKER[Celery Worker]

    WORKER -->|Discover Nearby Riders| GEO[Redis GEO]
    GEO --> REDIS

    WORKER -->|Validate Order and Rider Capacity| DB
    WORKER --> OFFERS[Rider Offers]
    OFFERS --> DB

    D -->|Accept Offer| ACCEPT[Offer Acceptance API]
    ACCEPT --> API
    API -->|Validate and Assign Rider| DB

    API --> SSE[SSE Live Tracking]
    DB -->|Order and Assignment Data| SSE
    SSE -->|Live Tracking Updates| C
```

## 4. Order Processing Workflow

1. The customer creates an order through the FastAPI application.
2. The API validates the request and stores the order in PostgreSQL.
3. The restaurant processes the order and updates its status.
4. The payment webhook verifies the payment using HMAC signature validation.
5. After the order is ready and payment is successful, dispatch can be requested.
6. The API submits an asynchronous dispatch task to Celery through Redis.
7. The Celery worker discovers eligible nearby riders using Redis GEO.
8. The worker checks rider availability, location, capacity, and existing offers.
9. Eligible rider offers are generated and stored in PostgreSQL.
10. A rider can accept an eligible offer through the API.
11. The application validates the offer and assigns the rider to the order.
12. The customer can follow order progress through Server-Sent Events.

## 5. Data Model

The main application entities are:

| Entity | Responsibility |
|---|---|
| Customer | Stores customer account information |
| Restaurant | Stores restaurant information |
| Rider | Stores rider account and availability information |
| Order | Stores order details, status, and rider assignment |
| Payment | Stores payment processing and webhook information |
| RiderOffer | Stores rider dispatch offers and their status |
| RiderLocation | Stores rider location information |

### Entity Relationships

- A customer can create multiple orders.
- A restaurant can receive multiple orders.
- Each order belongs to a customer and a restaurant.
- An order can be assigned to a rider.
- An order can have associated payment information.
- Rider offers associate riders with delivery orders.
- Rider location records support geographical rider discovery.

## 6. Background Dispatch

Celery processes dispatch operations asynchronously, preventing the API request from having to perform the complete rider-discovery process synchronously.

Redis has two important responsibilities in the system:

- **Task broker:** Transfers background task messages between the API and Celery worker.
- **Geospatial storage:** Supports nearby rider discovery through Redis GEO operations.

The dispatch process considers:

- Rider availability.
- Rider location and location freshness.
- Delivery proximity.
- Rider capacity.
- Existing offers and offer expiry.
- Order payment and readiness status.

The rider acceptance process validates the offer and order state before assigning the rider, helping prevent invalid or duplicate assignments.

## 7. Security Design

The application includes the following security mechanisms:

- JWT-based authentication.
- Role-based endpoint authorization.
- HMAC-SHA256 payment webhook signature verification.
- Webhook timestamp validation to reject stale requests.
- Idempotency protection for relevant operations.
- Environment variables for sensitive configuration.
- Separate test and production configuration.
- Evaluation endpoints controlled through environment configuration.

Actual credentials, JWT tokens, database passwords, and webhook secrets must not be committed to the repository.

## 8. Technical Trade-offs

| Design decision | Reason | Trade-off |
|---|---|---|
| FastAPI | Lightweight API framework with asynchronous request support | Blocking operations require careful management |
| PostgreSQL | Reliable relational persistence and transaction support | Requires database connection management |
| Redis GEO | Efficient geographical rider discovery | Depends on fresh rider location data |
| Celery | Supports asynchronous background processing | Requires worker monitoring and failure handling |
| SSE | Simple server-to-client live updates | Primarily supports one-way communication |
| JWT | Stateless authentication | Token expiry and secret rotation must be managed |
| Render | Simplified application deployment | Free-tier resource and availability limitations |

## 9. Testing and Validation

The project includes automated tests using Pytest.

### Verified Development Results

- 133 automated tests passed locally.
- Celery test task executed successfully locally.
- A load simulation successfully created 200 rider offers with zero reported errors or no-offer results.
- Production API and health endpoints verified.
- Production payment webhook successfully processed a test payment.
- Production dispatch endpoint successfully queued a background task.

### Production Verification Status

- Production API: Verified.
- Production health endpoint: Verified.
- Production payment webhook: Verified.
- Production dispatch task submission: Verified.
- Production rider offer generation and acceptance: Pending complete end-to-end verification.
- Production SSE tracking: Pending complete end-to-end verification.

Local automated tests and load simulation results are distinguished from production end-to-end verification.

## 10. Deployment

The application is deployed using Render.

### Production URLs

API:

https://tomato-live-qj0r.onrender.com

Swagger API Documentation:

https://tomato-live-qj0r.onrender.com/docs

### Deployment Configuration

The production deployment uses:

- FastAPI application.
- Hosted PostgreSQL database.
- Hosted Redis instance.
- Celery background worker.
- Environment-based configuration.

The Render service uses the following command to start the API and Celery worker:

```bash
python -m app.run_services
```

This supervisor starts both services within the same Render service.

Production configuration values and credentials are maintained through environment variables.

---

## Project Summary

Tomato Live demonstrates a backend architecture combining REST APIs, relational database management, Redis-based geospatial discovery, asynchronous background processing, payment webhook security, rider dispatch, and server-sent event tracking.

The project emphasizes modular backend development, asynchronous processing, data consistency, security, automated testing, and production deployment.
