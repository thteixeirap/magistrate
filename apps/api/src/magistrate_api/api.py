"""The HTTP API of runs, comparisons and suite history (PRD §9, design D5 and D7)."""

import hashlib
import json
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import magistrate
from magistrate.cli_compare import comparison_json
from magistrate.compare import RunMismatchError, compare_runs
from magistrate.regressions import RegressionList, top_regressions
from magistrate.report.model import DEFAULT_MAX_REGRESSIONS
from magistrate.runs import RunNotFoundError, load_run, write_run
from magistrate_api.db import make_engine, new_session
from magistrate_api.models import CaseResultRow, ComparisonRow, RunRow
from magistrate_api.projection import RunConflictError, artifact_sha256, project_run
from magistrate_contracts import RunArtifact, StatsConfig, TraceRef

__all__ = [
    "DEFAULT_CORS_ORIGINS",
    "HistoryEntry",
    "RunCreated",
    "Settings",
    "SuiteHistory",
    "SuiteList",
    "SuiteSummary",
    "create_app",
]

_ULID = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
_DEFAULT_HISTORY_LIMIT = 100
_MAX_HISTORY_LIMIT = 1000
_IN_BATCH = 500
# The local dashboard (apps/dashboard listens on :3100).
DEFAULT_CORS_ORIGINS = ("http://localhost:3100", "http://127.0.0.1:3100")


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    artifacts_dir: Path
    stats: StatsConfig = field(default_factory=StatsConfig)
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS


class RunCreated(BaseModel):
    run_id: str
    created: bool


class HistoryGit(BaseModel):
    commit: str | None
    branch: str | None
    pr: int | None


class HistoryTotals(BaseModel):
    cost_usd: float
    duration_s: float
    error_rate: float
    case_count: int


class HistoryInterval(BaseModel):
    low: float
    high: float
    level: float


class HistoryMetric(BaseModel):
    mean: float | None
    ci: HistoryInterval | None
    n: int


class HistoryLatency(BaseModel):
    p50: float
    p95: float


class HistoryEntry(BaseModel):
    run_id: str
    created_at: datetime
    git: HistoryGit
    mode: str
    dataset_hash: str
    target_version: str | None
    derived_from: str | None
    totals: HistoryTotals
    latency_ms: HistoryLatency | None
    metrics: dict[str, HistoryMetric]


class SuiteSummary(BaseModel):
    name: str
    run_count: int
    last_run_at: datetime


class SuiteList(BaseModel):
    suites: list[SuiteSummary]


class SuiteHistory(BaseModel):
    suite: str
    runs: list[HistoryEntry]


def _stats_hash(stats: StatsConfig, max_regressions: int = DEFAULT_MAX_REGRESSIONS) -> str:
    """The cache key of everything that shapes a `/compare` result besides the two runs."""
    key = {
        "stats": stats.model_dump(mode="json"),
        "magistrate_version": magistrate.__version__,
        "max_regressions": max_regressions,
    }
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _regressions_json(listed: RegressionList) -> dict[str, Any]:
    def trace(ref: TraceRef | None) -> dict[str, Any] | None:
        return None if ref is None else ref.model_dump(mode="json")

    return {
        "total": listed.total,
        "cases": [
            {
                "case_id": case.case_id,
                "deltas": [
                    {
                        "metric": d.name,
                        "critical": d.critical,
                        "base": d.base,
                        "head": d.head,
                        "delta": d.delta,
                    }
                    for d in case.deltas
                ],
                "base_trace_ref": trace(case.base_trace),
                "head_trace_ref": trace(case.head_trace),
                "diff": list(case.diff),
                "diff_lines_cut": case.diff_cut,
            }
            for case in listed.cases
        ],
    }


def _run_path(artifacts_dir: Path, run_id: str) -> Path:
    return artifacts_dir / run_id / "run.json"


def create_app(settings: Settings) -> FastAPI:
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:  # noqa: ANN401
        yield
        engine.dispose()

    app = FastAPI(title="Magistrate API", version="0.1.0", lifespan=lifespan)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "OPTIONS"],
            allow_credentials=False,
        )

    def get_session() -> Iterator[Session]:
        with new_session(engine) as session:
            yield session

    Db = Annotated[Session, Depends(get_session)]  # noqa: N806

    def read_run(run_id: str) -> RunArtifact:
        if not _ULID.match(run_id):
            raise HTTPException(404, f"run {run_id} not found")
        try:
            return load_run(str(_run_path(settings.artifacts_dir, run_id)))
        except RunNotFoundError:
            raise HTTPException(404, f"run {run_id} not found") from None

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def _project_once(session: Session, artifact: RunArtifact) -> bool:
        """Project and commit; a concurrent insert of the same rows is retried once."""
        for attempt in (1, 2):
            try:
                projected = project_run(session, artifact)
                session.commit()
            except IntegrityError:
                session.rollback()  # a competing request inserted the run, suite or dataset
                if attempt == 2:
                    raise
            else:
                return projected
        raise AssertionError  # pragma: no cover

    @app.post("/runs", response_model=RunCreated, status_code=201)
    def post_run(
        body: Annotated[bytes, Body(media_type="application/json")],
        response: Response,
        session: Db,
    ) -> RunCreated:
        try:
            artifact = RunArtifact.model_validate_json(body)
        except ValidationError as exc:
            raise HTTPException(
                422, detail=json.loads(exc.json(include_url=False, include_context=False))
            ) from None
        digest = artifact_sha256(artifact)
        path = _run_path(settings.artifacts_dir, artifact.run_id)
        conflict = f"run {artifact.run_id} already exists with different content"

        existing = session.get(RunRow, artifact.run_id)
        if existing is not None and existing.artifact_sha256 != digest:
            raise HTTPException(409, conflict)
        written = True
        try:
            write_run(path, artifact)
        except FileExistsError:
            written = False
            try:
                stored = load_run(str(path))
            except RunNotFoundError:
                raise HTTPException(409, conflict) from None
            if artifact_sha256(stored) != digest:
                raise HTTPException(409, conflict) from None
        try:
            projected = _project_once(session, artifact)
        except RunConflictError:
            raise HTTPException(409, conflict) from None
        created = written or projected
        if not created:
            response.status_code = 200
        return RunCreated(run_id=artifact.run_id, created=created)

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> Response:
        read_run(run_id)  # validates the file and the id
        content = _run_path(settings.artifacts_dir, run_id).read_bytes()
        return Response(content, media_type="application/json")

    @app.get("/compare")
    def compare(base: str, head: str, session: Db) -> JSONResponse:
        base_run, head_run = read_run(base), read_run(head)
        stats_hash = _stats_hash(settings.stats, DEFAULT_MAX_REGRESSIONS)
        key = (base_run.run_id, head_run.run_id, stats_hash)
        cached = session.get(ComparisonRow, key)
        if cached is not None:
            return JSONResponse(cached.result)
        try:
            comparison = compare_runs(base_run, head_run, settings.stats)
        except RunMismatchError as exc:
            raise HTTPException(422, str(exc)) from None
        result = comparison_json(comparison)
        result["top_regressions"] = _regressions_json(
            top_regressions(base_run, head_run, comparison, limit=DEFAULT_MAX_REGRESSIONS)
        )
        result = json.loads(json.dumps(result, ensure_ascii=False))
        stored = session.scalars(
            select(RunRow.run_id).where(RunRow.run_id.in_([base_run.run_id, head_run.run_id]))
        ).all()
        if len(set(stored)) == len({base_run.run_id, head_run.run_id}):
            session.add(
                ComparisonRow(
                    base_run_id=key[0], head_run_id=key[1], stats_hash=key[2], result=result
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()  # a competing request cached the same comparison
        return JSONResponse(result)

    @app.get("/suites", response_model=SuiteList)
    def suites(session: Db) -> SuiteList:
        rows = session.execute(
            select(RunRow.suite, func.count(), func.max(RunRow.created_at))
            .group_by(RunRow.suite)
            .order_by(RunRow.suite)
        ).all()
        return SuiteList(
            suites=[
                SuiteSummary(name=name, run_count=count, last_run_at=last)
                for name, count, last in rows
            ]
        )

    @app.get("/suites/{name}/history", response_model=SuiteHistory)
    def history(
        name: str,
        session: Db,
        limit: Annotated[int, Query(ge=1, le=_MAX_HISTORY_LIMIT)] = _DEFAULT_HISTORY_LIMIT,
    ) -> SuiteHistory:
        rows = session.scalars(
            select(RunRow)
            .where(RunRow.suite == name)
            .order_by(RunRow.created_at.desc(), RunRow.run_id.desc())
            .limit(limit)
        ).all()
        if not rows:
            raise HTTPException(404, f"suite {name} has no runs")
        latencies = _latencies(session, [row.run_id for row in rows])
        return SuiteHistory(
            suite=name, runs=[_entry(row, latencies.get(row.run_id)) for row in reversed(rows)]
        )

    return app


def _latencies(session: Session, run_ids: list[str]) -> dict[str, HistoryLatency]:
    """Median and p95 (linear interpolation) of `latency_ms` over every result of each run."""
    by_run: dict[str, list[float]] = {}
    # Batches keep the IN list under the 999 bound parameters of older SQLite builds.
    for start in range(0, len(run_ids), _IN_BATCH):
        batch = run_ids[start : start + _IN_BATCH]
        for run_id, latency in session.execute(
            select(CaseResultRow.run_id, CaseResultRow.latency_ms).where(
                CaseResultRow.run_id.in_(batch)
            )
        ):
            by_run.setdefault(run_id, []).append(latency)
    return {
        run_id: HistoryLatency(
            p50=float(np.percentile(values, 50)), p95=float(np.percentile(values, 95))
        )
        for run_id, values in by_run.items()
    }


def _entry(row: RunRow, latency: HistoryLatency | None) -> HistoryEntry:
    return HistoryEntry(
        run_id=row.run_id,
        created_at=row.created_at,
        git=HistoryGit(commit=row.git_commit, branch=row.git_branch, pr=row.git_pr),
        mode=row.mode,
        dataset_hash=row.dataset_hash,
        target_version=row.target_version,
        derived_from=row.derived_from,
        totals=HistoryTotals(
            cost_usd=row.cost_usd,
            duration_s=row.duration_s,
            error_rate=row.error_rate,
            case_count=row.case_count,
        ),
        latency_ms=latency,
        metrics={
            name: HistoryMetric(
                mean=aggregate.get("mean"), ci=aggregate.get("ci"), n=aggregate["n"]
            )
            for name, aggregate in row.aggregates.items()
        },
    )
