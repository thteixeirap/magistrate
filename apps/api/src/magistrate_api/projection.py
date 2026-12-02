"""Run artifacts to database rows: the projection, `sync` and `rebuild` (RPT-04, design D3-D6).

The `run.json` is the source of truth. Every row is derived from it alone (no ingestion
timestamp), so the same artifacts always project to the same rows, in any order.
"""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import Engine, delete, func, inspect, select
from sqlalchemy.orm import Session

from magistrate.report.model import case_status
from magistrate_api.db import new_session
from magistrate_api.models import (
    CaseResultRow,
    ComparisonRow,
    DatasetVersionRow,
    RunRow,
    SuiteRow,
)
from magistrate_contracts import RunArtifact

__all__ = [
    "ArtifactsDirError",
    "RunConflictError",
    "SchemaMissingError",
    "SyncReport",
    "artifact_sha256",
    "project_run",
    "rebuild",
    "scan_artifacts",
    "sync",
]

_TABLES = ("suites", "dataset_versions", "runs", "case_results", "comparisons")


class RunConflictError(ValueError):
    """A `run_id` that is already projected with different content (RPT-01: runs are immutable)."""

    def __init__(self, run_id: str) -> None:
        super().__init__(f"run {run_id} is already projected with different content")
        self.run_id = run_id


class ArtifactsDirError(RuntimeError):
    """The artifacts directory does not exist or is not a directory."""


class SchemaMissingError(RuntimeError):
    """The projection tables do not exist: `magistrate-api migrate` has not run."""


def artifact_sha256(artifact: RunArtifact) -> str:
    """SHA-256 of the canonical JSON of the artifact (sorted keys, no spaces): not of the bytes."""
    canonical = json.dumps(
        artifact.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def project_run(session: Session, artifact: RunArtifact) -> bool:
    """Project `artifact`; `True` when new, `False` when already there with the same content.

    Raises `RunConflictError` when the `run_id` exists with other content, leaving it untouched.
    """
    digest = artifact_sha256(artifact)
    existing = session.get(RunRow, artifact.run_id)
    if existing is not None:
        if existing.artifact_sha256 != digest:
            raise RunConflictError(artifact.run_id)
        return False

    if session.get(SuiteRow, artifact.suite) is None:
        session.add(SuiteRow(name=artifact.suite))
        session.flush()
    git = artifact.git
    session.add(
        RunRow(
            run_id=artifact.run_id,
            suite=artifact.suite,
            created_at=artifact.created_at,
            mode=str(artifact.mode.value),
            git_commit=git.commit if git else None,
            git_branch=git.branch if git else None,
            git_pr=git.pr if git else None,
            config_hash=artifact.config_hash,
            dataset_hash=artifact.dataset_hash,
            target_version=artifact.target_version,
            contracts_version=artifact.contracts_version,
            derived_from=artifact.derived_from,
            baseline_run_id=artifact.baseline_run_id,
            cost_usd=artifact.totals.cost_usd,
            duration_s=artifact.totals.duration_s,
            error_rate=artifact.totals.error_rate,
            case_count=len(artifact.cases),
            metrics={n: m.model_dump(mode="json") for n, m in artifact.metrics.items()},
            aggregates={n: a.model_dump(mode="json") for n, a in artifact.aggregates.items()},
            artifact_sha256=digest,
        )
    )
    session.flush()
    for result in artifact.cases:
        outcome = result.outcome
        ref = outcome.trace_ref if outcome else None
        session.add(
            CaseResultRow(
                run_id=artifact.run_id,
                case_id=result.case_id,
                repetition=result.repetition,
                status=case_status(result),
                scores=dict(result.scores),
                latency_ms=result.latency_ms,
                cost_usd=outcome.usage.cost_usd if outcome else None,
                cached=result.cached,
                trace_system=ref.system if ref else None,
                trace_id=ref.id if ref else None,
                trace_url=ref.url if ref else None,
            )
        )
    session.flush()
    _refresh_dataset_version(session, artifact)
    return True


def _refresh_dataset_version(session: Session, artifact: RunArtifact) -> None:
    """`first_seen_at` is the least `created_at` of the runs with the hash: order-independent."""
    first_seen = session.scalar(
        select(func.min(RunRow.created_at)).where(
            RunRow.suite == artifact.suite, RunRow.dataset_hash == artifact.dataset_hash
        )
    )
    assert first_seen is not None  # the run was just flushed
    version = session.get(DatasetVersionRow, (artifact.suite, artifact.dataset_hash))
    if version is None:
        session.add(
            DatasetVersionRow(
                suite=artifact.suite, dataset_hash=artifact.dataset_hash, first_seen_at=first_seen
            )
        )
    else:
        version.first_seen_at = first_seen
    session.flush()


@dataclass(slots=True)
class SyncReport:
    projected: int = 0
    present: int = 0
    invalid: list[str] = field(default_factory=list)
    """One line per file that is not a valid `RunArtifact`."""
    conflicts: list[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return bool(self.invalid or self.conflicts)


def scan_artifacts(artifacts_dir: Path) -> tuple[list[tuple[Path, RunArtifact]], list[str]]:
    """Every valid `run.json` under `artifacts_dir`, by `run_id`, and a line per invalid file."""
    found: list[tuple[Path, RunArtifact]] = []
    invalid: list[str] = []
    for path in sorted(artifacts_dir.rglob("run.json")):
        try:
            artifact = RunArtifact.model_validate_json(path.read_bytes())
            parts = path.relative_to(artifacts_dir).parts
            if parts != (artifact.run_id, "run.json"):
                invalid.append(
                    f"{path}: not at <artifacts>/{artifact.run_id}/run.json, where the API reads it"
                )
                continue
            found.append((path, artifact))
        except (ValidationError, OSError) as exc:
            reason = (
                f"{exc.error_count()} validation problem(s)"
                if isinstance(exc, ValidationError)
                else (exc.strerror or str(exc))
            )
            invalid.append(f"{path}: not a valid run.json ({reason})")
    found.sort(key=lambda item: (item[1].run_id, str(item[0])))
    return found, invalid


def _require_artifacts_dir(artifacts_dir: Path) -> None:
    if not artifacts_dir.is_dir():
        msg = f"the artifacts directory {artifacts_dir} does not exist or is not a directory"
        raise ArtifactsDirError(msg)


def _require_schema(engine: Engine) -> None:
    present = set(inspect(engine).get_table_names())
    missing = [name for name in _TABLES if name not in present]
    if missing:
        msg = f"the database has no table(s) {', '.join(missing)}: run `magistrate-api migrate`"
        raise SchemaMissingError(msg)


def _project_all(session: Session, artifacts_dir: Path, report: SyncReport) -> None:
    found, report.invalid = scan_artifacts(artifacts_dir)
    for path, artifact in found:
        try:
            if project_run(session, artifact):  # a conflict is raised before any write
                report.projected += 1
            else:
                report.present += 1
        except RunConflictError as exc:
            report.conflicts.append(f"{path}: {exc}")


def sync(engine: Engine, artifacts_dir: Path) -> SyncReport:
    """Project the runs of `artifacts_dir` that are not in the database yet."""
    _require_artifacts_dir(artifacts_dir)
    _require_schema(engine)
    report = SyncReport()
    with new_session(engine) as session, session.begin():
        _project_all(session, artifacts_dir, report)
    return report


def rebuild(engine: Engine, artifacts_dir: Path) -> SyncReport:
    """Delete the whole projection and project every artifact again, in one transaction."""
    _require_artifacts_dir(artifacts_dir)
    _require_schema(engine)
    report = SyncReport()
    with new_session(engine) as session, session.begin():
        for table in (ComparisonRow, CaseResultRow, RunRow, DatasetVersionRow, SuiteRow):
            session.execute(delete(table))
        _project_all(session, artifacts_dir, report)
    return report
