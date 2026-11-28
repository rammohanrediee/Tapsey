import asyncio
from uuid import UUID

from tal.db.session import SessionFactory, engine
from tal.features.evaluations.service import process_evaluation
from tal.worker.celery_app import celery_app


async def run_evaluation(evaluation_id: UUID) -> None:
    try:
        async with SessionFactory() as session:
            await process_evaluation(session, evaluation_id)
    finally:
        await engine.dispose()


@celery_app.task(name="tal.evaluation.process")  # type: ignore[untyped-decorator]
def process_evaluation_task(evaluation_id: str) -> None:
    asyncio.run(run_evaluation(UUID(evaluation_id)))
