
from celery import Celery

celery_app = Celery(
    "tomato_live",
    broker="redis://localhost:6379/0",
    backend="redis://localhost:6379/1",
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
