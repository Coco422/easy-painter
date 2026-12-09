from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import admin_routes
from app.db.base import Base
from app.models.generation_job import GenerationJob, JobStatus


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_overview_averages_successful_execution_and_total_wait_with_independent_sample_counts(db):
    created = datetime.now(timezone.utc) - timedelta(minutes=10)
    def job(id, status, start=None, finish=None, creation=created):
        return GenerationJob(id=id, prompt='duration test', model='model', status=status, created_at=creation,
                             started_at=creation + timedelta(seconds=start) if start is not None else None,
                             finished_at=creation + timedelta(seconds=finish) if finish is not None else None)
    db.add_all([
        job('success-a', JobStatus.SUCCEEDED, 30, 150),
        job('success-b', JobStatus.SUCCEEDED, 10, 70),
        job('missing-start', JobStatus.SUCCEEDED, finish=40),
        job('failed', JobStatus.FAILED, 1, 201),
        job('processing', JobStatus.PROCESSING, 60),
        job('queued', JobStatus.QUEUED),
        job('invalid-time', JobStatus.SUCCEEDED, -1, -2),
        job('missing-finish', JobStatus.SUCCEEDED, 30),
        job('outside-window', JobStatus.SUCCEEDED, 0, 600, creation=created - timedelta(days=2)),
    ])
    db.commit()
    result = admin_routes.admin_overview(window='24h', db=db, _={})
    assert result.total_jobs == 8
    assert result.avg_generation_seconds == 90
    assert result.generation_duration_samples == 2
    assert result.avg_total_seconds == 86.67
    assert result.total_duration_samples == 3
    # Existing execution percentiles still include failed jobs and keep their original zero clamp.
    assert result.p50_seconds == 90
    assert result.p95_seconds == 188
    result = admin_routes.admin_overview(window='7d', db=db, _={})
    assert result.avg_generation_seconds == 260 and result.generation_duration_samples == 3
    assert result.avg_total_seconds == 215 and result.total_duration_samples == 4


def test_overview_empty_samples_are_null_and_valid_zero_durations_are_counted(db):
    result = admin_routes.admin_overview(window='24h', db=db, _={})
    assert result.avg_generation_seconds is None and result.avg_total_seconds is None
    assert result.generation_duration_samples == result.total_duration_samples == 0
    now = datetime.now(timezone.utc)
    db.add(GenerationJob(prompt='instant mock', model='model', status=JobStatus.SUCCEEDED,
                         created_at=now, started_at=now, finished_at=now))
    db.commit()
    result = admin_routes.admin_overview(window='24h', db=db, _={})
    assert result.avg_generation_seconds == result.avg_total_seconds == 0
    assert result.generation_duration_samples == result.total_duration_samples == 1
