import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.pnr_service.apps.ports import ToolExecution
from services.pnr_service.domains.entities import (
    ArtifactKind,
    PnrRelease,
    PnrRun,
    PnrRunArtifact,
    RunStatus,
)
from services.pnr_service.domains.errors import (
    BundleIntegrityError,
    QueueUnavailable,
)

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakePnrRunRepository:
    """In-memory STA run repository implementing the port."""

    def __init__(self) -> None:
        self.runs: dict[UUID, PnrRun] = {}
        self.artifacts: dict[UUID, PnrRunArtifact] = {}
        self.releases: dict[UUID, PnrRelease] = {}
        self._tick = 0

    def _now(self) -> datetime:
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def seed_run(
        self,
        status: RunStatus = RunStatus.QUEUED,
        project_id: UUID | None = None,
    ) -> PnrRun:
        """Insert a run directly and return it."""
        now = self._now()
        run = PnrRun(
            id=uuid4(),
            project_id=project_id or uuid4(),
            handoff_id=uuid4(),
            deliverable_id=uuid4(),
            inputs=None,
            status=status,
            metrics=None,
            error_message=None,
            version=1,
            bundle_key=None,
            bundle_sha256=None,
            bundle_size_bytes=None,
            created_by_user_id=uuid4(),
            created_at=now,
            updated_at=now,
        )
        self.runs[run.id] = run
        return run

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> PnrRun:
        now = self._now()
        run = PnrRun(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            inputs=None,
            status=RunStatus.QUEUED,
            metrics=None,
            error_message=None,
            version=1,
            bundle_key=None,
            bundle_sha256=None,
            bundle_size_bytes=None,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.runs[run_id] = run
        return run

    async def get(self, run_id: UUID) -> PnrRun | None:
        return self.runs.get(run_id)

    async def list_for_project(self, project_id: UUID) -> list[PnrRun]:
        selected = [
            run for run in self.runs.values() if run.project_id == project_id
        ]
        return sorted(
            selected, key=lambda run: (run.created_at, run.id), reverse=True
        )

    async def cancel_queued(self, run_id: UUID) -> PnrRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        cancelled = replace(
            run,
            status=RunStatus.CANCELLED,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = cancelled
        return cancelled

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> PnrRun | None:
        run = self.runs.get(run_id)
        if run is None or not run.can_prepare:
            return None
        updated = replace(
            run,
            bundle_key=bundle_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = updated
        return updated

    async def record_inputs(self, run_id: UUID, inputs: dict) -> PnrRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.RUNNING:
            return None
        updated = replace(
            run,
            inputs=inputs,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = updated
        return updated

    async def claim_run(self, run_id: UUID) -> PnrRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        claimed = replace(
            run,
            status=RunStatus.RUNNING,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = claimed
        return claimed

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> PnrRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.RUNNING:
            return None
        finished = replace(
            run,
            status=status,
            metrics=metrics,
            error_message=error_message,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = finished
        return finished

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int:
        stale = [
            run
            for run in self.runs.values()
            if run.status is RunStatus.RUNNING and run.updated_at < cutoff
        ]
        for run in stale:
            self.runs[run.id] = replace(
                run,
                status=RunStatus.FAILED,
                error_message="Worker restarted while the run was executing",
                version=run.version + 1,
                updated_at=self._now(),
            )
        return len(stale)

    async def add_artifact(
        self,
        artifact_id: UUID,
        run_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> PnrRunArtifact:
        artifact = PnrRunArtifact(
            id=artifact_id,
            run_id=run_id,
            kind=ArtifactKind(kind),
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            created_at=self._now(),
        )
        self.artifacts[artifact_id] = artifact
        return artifact

    async def artifacts_for_run(self, run_id: UUID) -> list[PnrRunArtifact]:
        return sorted(
            (
                artifact
                for artifact in self.artifacts.values()
                if artifact.run_id == run_id
            ),
            key=lambda artifact: (artifact.created_at, artifact.id),
        )

    async def get_artifact(self, artifact_id: UUID) -> PnrRunArtifact | None:
        return self.artifacts.get(artifact_id)




    async def get_release_for_run(self, run_id: UUID) -> PnrRelease | None:
        for release in self.releases.values():
            if release.run_id == run_id:
                return release
        return None

    async def get_release(self, release_id: UUID) -> PnrRelease | None:
        return self.releases.get(release_id)

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> PnrRelease:
        existing = await self.get_release_for_run(run_id)
        if existing is not None:
            return existing
        release = PnrRelease(
            id=release_id,
            run_id=run_id,
            evidence=evidence,
            bundle_object_key=bundle_object_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            published_by_user_id=published_by_user_id,
            published_at=self._now(),
        )
        self.releases[release_id] = release
        return release

class FakePnrStorage:
    """In-memory object storage implementing StaStorage."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def seed_object(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def open(self, key: str) -> BinaryIO:
        if key not in self.objects:
            raise BundleIntegrityError(f"Object {key} is unavailable")
        return io.BytesIO(self.objects[key])

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
        self.objects[key] = data.read()


class FakeRunQueue:
    """In-memory queue implementing the RunQueue port."""

    def __init__(self) -> None:
        self.enqueued: list[UUID] = []
        self.fail_enqueue = False

    async def enqueue(self, run_id: UUID) -> None:
        if self.fail_enqueue:
            raise QueueUnavailable
        self.enqueued.append(run_id)


class FakePnrTools:
    """In-memory Yosys and OpenROAD stand-in for worker tests."""

    def __init__(
        self,
        convert_exit_code: int = 0,
        flow_exit_code: int = 0,
        log: str = "flow log\n",
        write_netlist: bool = True,
        write_outputs: bool = True,
    ) -> None:
        self.convert_exit_code = convert_exit_code
        self.flow_exit_code = flow_exit_code
        self.log = log
        self.write_netlist = write_netlist
        self.write_outputs = write_outputs
        self.converts: list[str] = []
        self.flows: list[tuple[str, dict]] = []

    async def convert_netlist(self, workdir, json_path, limits) -> ToolExecution:
        self.converts.append(json_path)
        if self.write_netlist and self.convert_exit_code == 0:
            target = workdir / "build/netlist.v"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("module counter(); endmodule\n", encoding="utf-8")
        return ToolExecution(self.convert_exit_code, "yosys log\n")

    async def run_flow(self, workdir, script_path, limits, env) -> ToolExecution:
        self.flows.append((script_path, env))
        if self.write_outputs and self.flow_exit_code == 0:
            build = workdir / "build"
            build.mkdir(parents=True, exist_ok=True)
            (build / "pnr.def").write_text("DEF\n", encoding="utf-8")
            (build / "pnr.gds").write_bytes(b"GDS")
        return ToolExecution(self.flow_exit_code, self.log)
