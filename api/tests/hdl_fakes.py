import asyncio
import hashlib
import io
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

from services.hdl_service.apps.errors import (
    DirectoryImmutable,
    DuplicatePath,
    EmptyWorkspace,
    PathConflict,
    QueueUnavailable,
    WorkspaceNameConflict,
    WorkspaceNotFound,
    WorkspaceTooLarge,
)
from services.hdl_service.apps.ports import (
    JobLimits,
    ToolResult,
    ToolSpec,
)
from services.hdl_service.domains.entities import (
    ArtifactKind,
    DeleteOutcome,
    FileKind,
    FileLanguage,
    FileRecord,
    Job,
    JobArtifact,
    JobDetail,
    JobStatus,
    JobType,
    RevisionDetail,
    RevisionFile,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
    WorkspaceRelease,
)
from services.hdl_service.domains.paths import language_for_path

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


def _parent_paths(path: str) -> list[str]:
    """Return every ancestor path of a workspace path, outermost first."""
    segments = path.split("/")
    return ["/".join(segments[:index]) for index in range(1, len(segments))]


class FakeHdlRepository:
    """In-memory HDL repository implementing the workspace methods."""

    def __init__(self, max_workspace_bytes: int = 10485760) -> None:
        self.workspaces: dict[UUID, Workspace] = {}
        self.files: dict[UUID, FileRecord] = {}
        self.revisions: dict[UUID, RevisionDetail] = {}
        self.jobs: dict[UUID, Job] = {}
        self.artifacts: dict[UUID, JobArtifact] = {}
        self.releases: dict[UUID, WorkspaceRelease] = {}
        self.max_workspace_bytes = max_workspace_bytes
        self.update_file_error: Exception | None = None
        self._tick = 0

    def _now(self) -> datetime:
        """Return a strictly increasing timestamp so ordering is deterministic."""
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def _detail(self, workspace: Workspace) -> WorkspaceDetail:
        file_count = sum(
            1
            for file in self.files.values()
            if file.workspace_id == workspace.id and file.kind == FileKind.FILE
        )
        revisions = sorted(
            (
                revision
                for revision in self.revisions.values()
                if revision.workspace_id == workspace.id
            ),
            key=lambda revision: revision.sequence,
            reverse=True,
        )
        return WorkspaceDetail(
            id=workspace.id,
            project_id=workspace.project_id,
            name=workspace.name,
            description=workspace.description,
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            created_by_user_id=workspace.created_by_user_id,
            created_at=workspace.created_at,
            updated_at=workspace.updated_at,
            file_count=file_count,
            revision_count=len(revisions),
            latest_revision=revisions[0] if revisions else None,
        )

    def seed_workspace(
        self,
        project_id: UUID | None = None,
        name: str | None = None,
        description: str | None = None,
        created_by_user_id: UUID | None = None,
        top_module: str | None = None,
        simulation_top_module: str | None = None,
    ) -> WorkspaceDetail:
        """Insert a workspace directly and return its detail."""
        now = self._now()
        workspace = Workspace(
            id=uuid4(),
            project_id=project_id or uuid4(),
            name=name or f"workspace-{self._tick}",
            description=description,
            top_module=top_module,
            simulation_top_module=simulation_top_module,
            created_by_user_id=created_by_user_id or uuid4(),
            created_at=now,
            updated_at=now,
        )
        self.workspaces[workspace.id] = workspace
        return self._detail(workspace)

    def _name_taken(
        self, project_id: UUID, name: str, *, excluding: UUID | None = None
    ) -> bool:
        return any(
            workspace.id != excluding
            and workspace.project_id == project_id
            and workspace.name == name
            for workspace in self.workspaces.values()
        )

    async def add_workspace(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        created_by_user_id: UUID,
    ) -> Workspace:
        if self._name_taken(project_id, name):
            raise WorkspaceNameConflict
        now = self._now()
        workspace = Workspace(
            id=uuid4(),
            project_id=project_id,
            name=name,
            description=description,
            top_module=None,
            simulation_top_module=None,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.workspaces[workspace.id] = workspace
        return workspace

    async def list_workspaces(self, project_id: UUID) -> list[Workspace]:
        workspaces = [
            workspace
            for workspace in self.workspaces.values()
            if workspace.project_id == project_id
        ]
        return sorted(
            workspaces,
            key=lambda workspace: (workspace.created_at, workspace.id),
            reverse=True,
        )

    async def get_workspace(self, workspace_id: UUID) -> WorkspaceDetail | None:
        workspace = self.workspaces.get(workspace_id)
        return self._detail(workspace) if workspace is not None else None

    async def update_workspace(
        self,
        workspace_id: UUID,
        name: str,
        description: str | None,
        top_module: str | None,
        simulation_top_module: str | None,
    ) -> WorkspaceDetail | None:
        workspace = self.workspaces.get(workspace_id)
        if workspace is None:
            return None
        if self._name_taken(workspace.project_id, name, excluding=workspace_id):
            raise WorkspaceNameConflict
        updated = replace(
            workspace,
            name=name,
            description=description,
            top_module=top_module,
            simulation_top_module=simulation_top_module,
            updated_at=self._now(),
        )
        self.workspaces[workspace_id] = updated
        return self._detail(updated)

    def _workspace_files(self, workspace_id: UUID) -> list[FileRecord]:
        return [
            file
            for file in self.files.values()
            if file.workspace_id == workspace_id
        ]

    async def add_file(
        self,
        file_id: UUID,
        workspace_id: UUID,
        path: str,
        kind: FileKind,
        language: FileLanguage | None,
        content_sha256: str | None,
        size_bytes: int,
        updated_by_user_id: UUID,
    ) -> FileRecord:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        existing = {file.path: file for file in self._workspace_files(workspace_id)}
        if path in existing:
            raise DuplicatePath

        for parent in _parent_paths(path):
            row = existing.get(parent)
            if row is not None:
                if row.kind == FileKind.FILE:
                    raise PathConflict
                continue
            now = self._now()
            directory = FileRecord(
                id=uuid4(),
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                version=1,
                created_at=now,
                updated_at=now,
                updated_by_user_id=updated_by_user_id,
            )
            self.files[directory.id] = directory
            existing[parent] = directory

        now = self._now()
        record = FileRecord(
            id=file_id,
            workspace_id=workspace_id,
            path=path,
            kind=kind,
            language=language,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            version=1,
            created_at=now,
            updated_at=now,
            updated_by_user_id=updated_by_user_id,
        )
        self.files[file_id] = record
        return record

    async def list_files(self, workspace_id: UUID) -> list[FileRecord]:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        return sorted(
            self._workspace_files(workspace_id), key=lambda file: file.path
        )

    async def get_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> FileRecord | None:
        record = self.files.get(file_id)
        if record is None or record.workspace_id != workspace_id:
            return None
        return record

    async def update_file(
        self,
        workspace_id: UUID,
        file_id: UUID,
        path: str,
        content_sha256: str,
        size_bytes: int,
        language: FileLanguage,
        expected_version: int,
        updated_by_user_id: UUID,
    ) -> FileRecord | None:
        if self.update_file_error is not None:
            raise self.update_file_error

        record = await self.get_file(workspace_id, file_id)
        if record is None:
            return None
        if record.kind == FileKind.DIR:
            raise DirectoryImmutable
        if record.version != expected_version:
            return None

        existing = {
            file.path: file
            for file in self.files.values()
            if file.workspace_id == workspace_id
        }
        new_parents = []
        for parent in _parent_paths(path):
            row = existing.get(parent)
            if row is None:
                new_parents.append(parent)
            elif row.kind == FileKind.FILE:
                raise PathConflict

        if any(
            file.workspace_id == workspace_id
            and file.path == path
            and file.id != file_id
            for file in self.files.values()
        ):
            raise DuplicatePath

        now = self._now()
        for parent in new_parents:
            directory = FileRecord(
                id=uuid4(),
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                version=1,
                created_at=now,
                updated_at=now,
                updated_by_user_id=updated_by_user_id,
            )
            self.files[directory.id] = directory

        updated = replace(
            record,
            path=path,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            language=language,
            version=record.version + 1,
            updated_at=self._now(),
            updated_by_user_id=updated_by_user_id,
        )
        self.files[file_id] = updated
        return updated

    async def delete_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> DeleteOutcome:
        record = await self.get_file(workspace_id, file_id)
        if record is None:
            return DeleteOutcome.NOT_FOUND
        if record.kind == FileKind.DIR and any(
            file.workspace_id == workspace_id
            and file.path.startswith(f"{record.path}/")
            for file in self.files.values()
        ):
            return DeleteOutcome.NOT_EMPTY
        del self.files[file_id]
        return DeleteOutcome.DELETED

    async def create_revision(
        self,
        revision_id: UUID,
        workspace_id: UUID,
        message: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        workspace = self.workspaces.get(workspace_id)
        if workspace is None:
            raise WorkspaceNotFound

        records = await self.list_files(workspace_id)
        file_records = [record for record in records if record.kind == FileKind.FILE]
        if not file_records:
            raise EmptyWorkspace
        if sum(record.size_bytes for record in file_records) > (
            self.max_workspace_bytes
        ):
            raise WorkspaceTooLarge

        sequence = 1 + max(
            (
                revision.sequence
                for revision in self.revisions.values()
                if revision.workspace_id == workspace_id
            ),
            default=0,
        )
        files = [
            RevisionFile(
                path=record.path,
                kind=record.kind,
                language=record.language,
                size_bytes=record.size_bytes,
                sha256=record.content_sha256,
            )
            for record in records
        ]
        revision = RevisionDetail(
            id=revision_id,
            workspace_id=workspace_id,
            sequence=sequence,
            message=message,
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            file_count=len(file_records),
            created_by_user_id=created_by_user_id,
            created_at=self._now(),
            files=files,
        )
        self.revisions[revision_id] = revision
        return revision

    async def list_revisions(
        self, workspace_id: UUID
    ) -> list[RevisionSummary]:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        revisions = sorted(
            (
                revision
                for revision in self.revisions.values()
                if revision.workspace_id == workspace_id
            ),
            key=lambda revision: revision.sequence,
            reverse=True,
        )
        return [
            RevisionSummary(
                id=revision.id,
                workspace_id=revision.workspace_id,
                sequence=revision.sequence,
                message=revision.message,
                top_module=revision.top_module,
                simulation_top_module=revision.simulation_top_module,
                file_count=revision.file_count,
                created_by_user_id=revision.created_by_user_id,
                created_at=revision.created_at,
            )
            for revision in revisions
        ]

    async def get_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> RevisionDetail | None:
        revision = self.revisions.get(revision_id)
        if revision is None or revision.workspace_id != workspace_id:
            return None
        return revision

    def seed_job(
        self,
        *,
        workspace_id: UUID | None = None,
        revision_id: UUID | None = None,
        job_type: JobType = JobType.COMPILE,
        status: JobStatus = JobStatus.QUEUED,
        tool_name: str = "icarus",
        top_module: str | None = None,
    ) -> Job:
        """Insert a job directly and return it."""
        job = Job(
            id=uuid4(),
            workspace_id=workspace_id or uuid4(),
            revision_id=revision_id or uuid4(),
            revision_sequence=1,
            job_type=JobType(job_type),
            status=JobStatus(status),
            tool_name=tool_name,
            tool_version=None,
            command=None,
            top_module=top_module,
            exit_code=None,
            error_message=None,
            created_by_user_id=uuid4(),
            created_at=self._now(),
            started_at=None,
            finished_at=None,
        )
        self.jobs[job.id] = job
        return job

    def seed_queued_job(
        self,
        *,
        manifest_files: list[tuple[str, str | bytes]] | None = None,
        storage: "FakeHdlStorage | None" = None,
        job_type: JobType = JobType.COMPILE,
        top_module: str | None = None,
    ) -> Job:
        """Insert a workspace, revision, and queued job for worker tests."""
        workspace = self.seed_workspace(top_module=top_module)
        files = []
        for path, content in manifest_files or []:
            data = content.encode("utf-8") if isinstance(content, str) else content
            sha256 = hashlib.sha256(data).hexdigest()
            files.append(
                RevisionFile(
                    path=path,
                    kind=FileKind.FILE,
                    language=language_for_path(path),
                    size_bytes=len(data),
                    sha256=sha256,
                )
            )
            if storage is not None:
                storage.seed_object(
                    f"hdl/workspaces/{workspace.id}/blobs/{sha256}", data
                )

        revision = RevisionDetail(
            id=uuid4(),
            workspace_id=workspace.id,
            sequence=1,
            message=None,
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            file_count=len(files),
            created_by_user_id=workspace.created_by_user_id,
            created_at=self._now(),
            files=files,
        )
        self.revisions[revision.id] = revision

        job = Job(
            id=uuid4(),
            workspace_id=workspace.id,
            revision_id=revision.id,
            revision_sequence=revision.sequence,
            job_type=JobType(job_type),
            status=JobStatus.QUEUED,
            tool_name="yosys" if job_type == JobType.SYNTHESIZE else "icarus",
            tool_version=None,
            command=None,
            top_module=top_module,
            exit_code=None,
            error_message=None,
            created_by_user_id=workspace.created_by_user_id,
            created_at=self._now(),
            started_at=None,
            finished_at=None,
        )
        self.jobs[job.id] = job
        return job

    def seed_job_status(
        self,
        job_id: UUID | str,
        status: str,
        started_at: datetime | None = None,
    ) -> None:
        """Force a job's status, and optionally its start time."""
        job_id = UUID(str(job_id))
        job = self.jobs[job_id]
        self.jobs[job_id] = replace(
            job,
            status=JobStatus(status),
            started_at=(
                job.started_at if started_at is None else started_at
            ),
        )

    def artifact_names(self, job_id: UUID) -> list[str]:
        """Return a job's artifact filenames in upload order."""
        return [
            artifact.filename
            for artifact in self.artifacts.values()
            if artifact.job_id == job_id
        ]

    def seed_artifact(
        self,
        job_id: UUID,
        kind: str,
        filename: str,
        content_type: str,
        data: bytes,
        object_key: str | None = None,
    ) -> JobArtifact:
        """Insert an artifact row directly and return it."""
        artifact = JobArtifact(
            id=uuid4(),
            job_id=job_id,
            kind=ArtifactKind(kind),
            filename=filename,
            content_type=content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            object_key=object_key or f"hdl/jobs/{job_id}/{uuid4()}",
            created_at=self._now(),
        )
        self.artifacts[artifact.id] = artifact
        return artifact

    async def add_job(
        self,
        job_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        job_type: JobType,
        tool_name: str,
        top_module: str | None,
        created_by_user_id: UUID,
    ) -> Job:
        revision = self.revisions[revision_id]
        job = Job(
            id=job_id,
            workspace_id=workspace_id,
            revision_id=revision_id,
            revision_sequence=revision.sequence,
            job_type=JobType(job_type),
            status=JobStatus.QUEUED,
            tool_name=tool_name,
            tool_version=None,
            command=None,
            top_module=top_module,
            exit_code=None,
            error_message=None,
            created_by_user_id=created_by_user_id,
            created_at=self._now(),
            started_at=None,
            finished_at=None,
        )
        self.jobs[job_id] = job
        return job

    async def list_jobs(
        self,
        workspace_id: UUID,
        job_type: JobType | None,
        status: JobStatus | None,
        revision_id: UUID | None,
    ) -> list[Job]:
        jobs = [
            job
            for job in self.jobs.values()
            if job.workspace_id == workspace_id
            and (job_type is None or job.job_type == job_type)
            and (status is None or job.status == status)
            and (revision_id is None or job.revision_id == revision_id)
        ]
        return sorted(
            jobs, key=lambda job: (job.created_at, job.id), reverse=True
        )

    async def get_job(self, job_id: UUID) -> JobDetail | None:
        job = self.jobs.get(job_id)
        if job is None:
            return None
        return JobDetail(
            **asdict(job), artifacts=await self.list_artifacts(job_id)
        )

    async def claim_job(self, job_id: UUID) -> Job | None:
        job = self.jobs.get(job_id)
        if job is None or job.status != JobStatus.QUEUED:
            return None
        claimed = replace(
            job, status=JobStatus.RUNNING, started_at=self._now()
        )
        self.jobs[job_id] = claimed
        return claimed

    async def finish_job(
        self,
        job_id: UUID,
        status: JobStatus,
        tool_name: str,
        tool_version: str | None,
        command: str | None,
        exit_code: int | None,
        error_message: str | None,
    ) -> bool:
        job = self.jobs.get(job_id)
        if job is None or job.status not in (JobStatus.QUEUED, JobStatus.RUNNING):
            return False
        self.jobs[job_id] = replace(
            job,
            status=JobStatus(status),
            tool_name=tool_name,
            tool_version=tool_version,
            command=command,
            exit_code=exit_code,
            error_message=error_message,
            finished_at=self._now(),
        )
        return True

    async def cancel_queued_job(self, job_id: UUID) -> Job | None:
        job = self.jobs.get(job_id)
        if job is None or job.status != JobStatus.QUEUED:
            return None
        cancelled = replace(
            job, status=JobStatus.CANCELLED, finished_at=self._now()
        )
        self.jobs[job_id] = cancelled
        return cancelled

    async def mark_stale_jobs_failed(self, cutoff: datetime) -> int:
        stale = [
            job
            for job in self.jobs.values()
            if job.status == JobStatus.RUNNING
            and job.started_at is not None
            and job.started_at < cutoff
        ]
        for job in stale:
            self.jobs[job.id] = replace(
                job,
                status=JobStatus.FAILED,
                error_message="Worker restarted while the job was running",
                finished_at=self._now(),
            )
        return len(stale)

    async def add_artifact(
        self,
        artifact_id: UUID,
        job_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> JobArtifact:
        artifact = JobArtifact(
            id=artifact_id,
            job_id=job_id,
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

    async def get_artifact(self, artifact_id: UUID) -> JobArtifact | None:
        return self.artifacts.get(artifact_id)

    async def list_artifacts(self, job_id: UUID) -> list[JobArtifact]:
        return sorted(
            (
                artifact
                for artifact in self.artifacts.values()
                if artifact.job_id == job_id
            ),
            key=lambda artifact: (artifact.created_at, artifact.id),
        )

    async def get_release_for_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> WorkspaceRelease | None:
        for release in self.releases.values():
            if (
                release.workspace_id == workspace_id
                and release.revision_id == revision_id
            ):
                return release
        return None

    async def get_release(self, release_id: UUID) -> WorkspaceRelease | None:
        return self.releases.get(release_id)

    async def add_release(
        self,
        release_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        policy: dict,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> WorkspaceRelease:
        existing = await self.get_release_for_revision(workspace_id, revision_id)
        if existing is not None:
            return existing
        release = WorkspaceRelease(
            id=release_id,
            workspace_id=workspace_id,
            revision_id=revision_id,
            policy=policy,
            evidence=evidence,
            bundle_object_key=bundle_object_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            published_by_user_id=published_by_user_id,
            published_at=self._now(),
        )
        self.releases[release_id] = release
        return release


class FakeJobQueue:
    """In-memory queue implementing the JobQueue port."""

    def __init__(self) -> None:
        self.enqueued: list[str] = []
        self.aborted: list[str] = []
        self.fail_enqueue = False
        self.abort_result = True

    async def enqueue(self, job_id: UUID) -> None:
        if self.fail_enqueue:
            raise QueueUnavailable
        self.enqueued.append(str(job_id))

    async def abort(self, job_id: UUID) -> bool:
        self.aborted.append(str(job_id))
        return self.abort_result


class FakeHdlStorage:
    """In-memory workspace storage implementing the HdlStorage protocol."""

    def __init__(
        self,
        put_error: Exception | None = None,
        open_error: Exception | None = None,
    ) -> None:
        self.puts: list[tuple[str, bytes, int, str]] = []
        self.removes: list[str] = []
        self.objects: dict[str, bytes] = {}
        self.put_error = put_error
        self.open_error = open_error

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
        if self.put_error is not None:
            raise self.put_error
        payload = data.read()
        self.puts.append((key, payload, length, content_type))
        self.objects[key] = payload

    def open(self, key: str) -> BinaryIO:
        if self.open_error is not None:
            raise self.open_error
        return io.BytesIO(self.objects[key])

    def remove(self, key: str) -> None:
        self.removes.append(key)
        self.objects.pop(key, None)

    def seed_object(self, key: str, data: bytes) -> None:
        """Store an object without recording it as a port upload."""
        self.objects[key] = data


class FakeToolchain:
    """In-memory toolchain recording specs and returning configured results.

    It also implements every adapter protocol, so it can be passed directly to
    ``run_job`` in place of a real ``Toolchain``.
    """

    def __init__(
        self,
        result: ToolResult | None = None,
        *,
        cancel: bool = False,
        exception: Exception | None = None,
        files: dict[str, bytes] | None = None,
        links: dict[str, str] | None = None,
        render_result: ToolResult | None = None,
        render_exception: Exception | None = None,
        render_files: dict[str, bytes] | None = None,
    ) -> None:
        self.result = result or ToolResult(
            tool_name="fake",
            tool_version="1.0",
            command="fake",
            exit_code=0,
            log="ok\n",
            generated=[],
        )
        self.render_result = render_result or ToolResult(
            tool_name="netlistsvg",
            tool_version="1.0",
            command="netlistsvg",
            exit_code=0,
            log="rendered\n",
            generated=[],
        )
        self.cancel = cancel
        self.exception = exception
        self.files = files or {}
        self.links = links or {}
        self.render_exception = render_exception
        self.render_files = render_files or {}
        self.specs: list[ToolSpec] = []
        self.renders: list[tuple[Path, str, JobLimits]] = []
        self.compiler = self
        self.simulator = self
        self.synthesizer = self
        self.schematic_renderer = self

    @staticmethod
    def _write_files(workdir: Path, files: dict[str, bytes]) -> None:
        for path, data in files.items():
            target = workdir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    @staticmethod
    def _write_links(workdir: Path, links: dict[str, str]) -> None:
        for path, target in links.items():
            link = workdir / path
            link.parent.mkdir(parents=True, exist_ok=True)
            link.unlink(missing_ok=True)
            link.symlink_to(target)

    async def _run(self, spec: ToolSpec) -> ToolResult:
        self.specs.append(spec)
        self._write_files(spec.workdir, self.files)
        self._write_links(spec.workdir, self.links)
        if self.cancel:
            raise asyncio.CancelledError
        if self.exception is not None:
            raise self.exception
        return self.result

    async def compile(self, spec: ToolSpec) -> ToolResult:
        return await self._run(spec)

    async def simulate(self, spec: ToolSpec) -> ToolResult:
        return await self._run(spec)

    async def synthesize(self, spec: ToolSpec) -> ToolResult:
        return await self._run(spec)

    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolResult:
        self.renders.append((workdir, netlist_path, limits))
        self._write_files(workdir, self.render_files)
        if self.cancel:
            raise asyncio.CancelledError
        if self.render_exception is not None:
            raise self.render_exception
        return self.render_result
