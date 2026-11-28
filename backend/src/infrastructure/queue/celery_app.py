from collections.abc import Callable
from typing import Any, ParamSpec, Protocol, cast

from celery import Celery

from src.core.config import settings

celery_app = Celery(
    "nlp_doc_chat_worker",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["src.infrastructure.queue.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    # Without acks_late, a worker crash mid-ingestion loses the task (Celery
    # acks on receipt by default) and the job is stuck at PROCESSING. This is
    # safe because ingestion is idempotent (deterministic chunk IDs).
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Cap Redis backend result retention so the results DB does not grow
    # unbounded on a busy deployment.
    result_expires=3600,
)


_P = ParamSpec("_P")


class CeleryTask(Protocol[_P]):
    """Typed view of a Celery ``Task`` object.

    Why this exists
    ---------------
    ``celery_app.task(...)`` returns ``Any``, so decorating a function with
    it strips the signature — under ``mypy --strict`` that manifests as
    ``[untyped-decorator]``, and every ``.delay(...)`` call site loses type
    checking.

    ``celery_task(name)`` below casts the decorated result back to this
    protocol, so ``ingest_document_task`` remains
    ``CeleryTask[[str, str, str]]`` — argument types on ``.delay`` are
    checked against the original function signature.

    Method semantics
    ----------------
    * ``delay(*args, **kwargs)`` mirrors the *task function* signature
      exactly (via ``ParamSpec``). It intentionally does **not** accept
      Celery runtime options (``countdown``, ``eta``, ``queue``, …).
    * ``apply_async(args=(...), kwargs={...}, **options)`` follows Celery's
      own API: task positionals go in ``args``, task kwargs in ``kwargs``,
      and every remaining keyword is a Celery runtime option (``Any``).

    If a call site wants a Celery runtime option, it uses ``apply_async`` —
    which makes the intent explicit and keeps ``delay`` fully type-checked.
    """

    def delay(self, *args: _P.args, **kwargs: _P.kwargs) -> Any: ...

    def apply_async(
        self,
        args: tuple[Any, ...] | None = None,
        kwargs: dict[str, Any] | None = None,
        **options: Any,
    ) -> Any: ...

    def __call__(self, *args: _P.args, **kwargs: _P.kwargs) -> Any: ...


def celery_task(name: str) -> Callable[[Callable[_P, Any]], CeleryTask[_P]]:
    """Type-preserving wrapper around ``celery_app.task``.

    Usage mirrors ``@celery_app.task(name=...)``:

        @celery_task("ingest_document")
        def ingest_document_task(document_id: str, file_path: str, job_id: str) -> None:
            ...

    Type-checking outcomes:

      * ``ingest_document_task.delay("doc_…", "/path", "job_…")`` — passes.
      * ``ingest_document_task.delay(1, 2, 3)`` — mypy error.
      * ``ingest_document_task.delay("doc_…", "/path", "job_…", countdown=5)`` —
        mypy error (``countdown`` is not in the task signature). Use
        ``apply_async(args=(…), countdown=5)`` instead — the Celery-idiomatic
        call for runtime options.
    """

    def decorator(func: Callable[_P, Any]) -> CeleryTask[_P]:
        return cast(CeleryTask[_P], celery_app.task(name=name)(func))

    return decorator
