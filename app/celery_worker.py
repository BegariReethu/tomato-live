import os
from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

celery_app = Celery(
    "tomato_live",
    broker=f"{REDIS_URL.rstrip('/')}/0",
    backend=f"{REDIS_URL.rstrip('/')}/1",
    include=["app.dispatch_tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    broker_connection_retry_on_startup=True
)