# Tomato Live — System Architecture

## 1. Overview

Tomato Live is a real-time food ordering and delivery backend built using FastAPI, PostgreSQL, Redis, and Celery.

The system manages order creation, payment verification, rider discovery, asynchronous dispatch, rider assignment, and live order tracking.

## 2. Technology Architecture

| Layer | Technology | Responsibility |
|---|---|---|
| API | FastAPI | HTTP endpoints and request handling |
| Authentication | JWT | Identity verification and role-based access |
| Database | PostgreSQL | Persistent application data |
| ORM | SQLAlchemy | Database operations |
| Geolocation | Redis GEO | Nearby rider discovery |
| Background processing | Celery | Asynchronous dispatch tasks |
| Message broker | Redis | Background task communication |
| Tracking | Server-Sent Events | Live order tracking |
| Testing | Pytest | Automated testing |
| Deployment | Render | Production hosting |

## 3. Architecture Diagram

```mermaid
flowchart TD
    C[Customer] --> API[FastAPI Application]
    R[Restaurant] --> API
    D[Rider] --> API

    API --> AUTH[JWT Authentication]
    API --> DB[(PostgreSQL)]
    API --> REDIS[(Redis)]

    API --> PAY[Payment Webhook]
    PAY --> DB

    API --> QUEUE[Celery Task Queue]
    QUEUE --> WORKER[Celery Worker]

    WORKER --> REDIS
    WORKER --> DB
    WORKER --> GEO[Nearby Rider Discovery]

    GEO --> OFFERS[Rider Offers]
    OFFERS --> DB

    D --> LOC[Rider Location Updates]
    LOC --> REDIS

    API --> SSE[SSE Live Tracking]
    SSE --> C
```

## 4. Order Processing Workflow

1. Customer creates an order through the FastAPI application.
2. The API validates the request and stores the order in PostgreSQL.
3. Restaurant updates the order status.
4. Payment webhook verifies the payment using HMAC signature validation.
5. Once the order is ready and payment is successful, dispatch can be requested.
6. The API queues an asynchronous Celery task.
7. The worker discovers eligible nearby riders using Redis GEO.
8. Rider offers are generated and stored.
9. A rider can accept an eligible offer.
10. The order can be tracked using Server-Sent Events.

## 5. Data Model

The main application entities are:

| Entity | Responsibility |
|---|---|
| Customer | Stores customer account information |
| Restaurant | Stores restaurant information |
| Rider | Stores rider account and availability information |
| Order | Stores order details, status, and assignment |
| Payment | Stores payment processing and webhook information |
| RiderOffer | Stores rider dispatch offers and their status |
| RiderLocation | Stores rider location information |

### Entity Relationships

- A customer can create multiple orders.
- A restaurant can receive multiple orders.
- An order belongs to a customer and a restaurant.
- An order can be assigned to a rider.
- An order can have payment information.
- Rider offers associate riders with delivery orders.
- Rider location records support geographical rider discovery.

## 6. Background Dispatch

Celery handles dispatch operations asynchronously so that the API does not need to perform the complete rider-discovery process inside the HTTP request.

Redis acts as the Celery broker and also supports geographical rider discovery.

The dispatch process considers:

- Rider availability.
- Rider location.
- Delivery proximity.
- Rider capacity.
- Existing offers and offer expiry.
- Order payment and readiness status.

## 7. Security Design

- JWT-based authentication.
- Role-based endpoint authorization.
- HMAC signature verification for payment webhooks.
- Webhook timestamp validation.
- Idempotency protection for relevant operations.
- Environment variables for sensitive configuration.
- Separate test and production configuration.

## 8. Technical Trade-offs

| Design decision | Reason | Trade-off |
|---|---|---|
| FastAPI | Lightweight asynchronous API framework | Requires careful management of blocking operations |
| PostgreSQL | Reliable relational persistence | Requires database connection management |
| Redis GEO | Efficient nearby rider discovery | Depends on location freshness |
| Celery | Asynchronous background processing | Requires worker monitoring and retry handling |
| SSE | Simple server-to-client live updates | Primarily supports one-way communication |
| JWT | Stateless authentication | Token expiry and secret rotation must be managed |
| Render deployment | Simplified hosting | Free-tier resource and availability limitations |

## 9. Testing and Validation

The project includes automated tests using Pytest.

Verified development results:

- 133 automated tests passed locally.
- Celery test task executed successfully locally.
- Production API and health endpoints verified.
- Production payment webhook successfully processed a test payment.
- Production dispatch endpoint successfully queued a task.

Production rider offer generation, acceptance, and SSE tracking remain subject to final end-to-end verification.

## 10. Deployment

The application is deployed using Render.

Production API:

https://tomato-live-qj0r.onrender.com

Swagger documentation:

https://tomato-live-qj0r.onrender.com/docs

The deployment uses `app.run_services` to start the API and Celery worker in the same Render service.
