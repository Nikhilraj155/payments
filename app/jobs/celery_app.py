from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery("payment_service", broker=settings.redis_url, backend=settings.redis_url)
celery_app.autodiscover_tasks(["app.jobs"])
celery_app.conf.beat_schedule = {
    "reconciliation-every-15-minutes": {
        "task": "app.jobs.tasks.reconciliation_job",
        "schedule": settings.reconciliation_interval_minutes * 60,
    },
    "key-expiry-hourly": {
        "task": "app.jobs.tasks.key_expiry_job",
        "schedule": 60 * 60,
    },
    "webhook-delivery-every-minute": {
        "task": "app.jobs.tasks.webhook_delivery_job",
        "schedule": 60,
    },
    "idempotency-cleanup-hourly": {
        "task": "app.jobs.tasks.idempotency_cleanup_job",
        "schedule": 60 * 60,
    },
    "request-log-cleanup-daily": {
        "task": "app.jobs.tasks.request_log_cleanup_job",
        "schedule": 24 * 60 * 60,
    },
}
celery_app.conf.timezone = "UTC"
