from celery import shared_task

from .services import expire_stale_transfers as _expire_stale_transfers


@shared_task(name="apps.transfers.tasks.expire_stale_transfers")
def expire_stale_transfers():
    return _expire_stale_transfers()
