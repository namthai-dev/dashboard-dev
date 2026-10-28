import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { Banner } from "../components/Banner";
import { CodeEditor } from "../components/CodeEditor";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EditWorkspaceDialog } from "../components/create/EditWorkspaceDialog";
import { NewWorkspaceRevisionDialog } from "../components/create/NewWorkspaceRevisionDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { FileTree } from "../components/FileTree";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import { formatBytes, formatDate, formatDateTime } from "../lib/format";
import { ApiError } from "../services/http";
import { listJobs } from "../services/jobs";
import { getProject } from "../services/projects";
import {
  createFile,
  deleteFile,
  downloadWorkspaceZip,
  getFile,
  getWorkspace,
  listFiles,
  listRevisions,
  updateFile,
  updateWorkspace,
} from "../services/workspaces";
import type {
  WorkspaceFile,
  WorkspaceFileDetail,
  WorkspaceFileKind,
} from "../types";

const NAME_MAX_LENGTH = 200;
const DESCRIPTION_MAX_LENGTH = 2000;
const MODULE_NAME_MAX_LENGTH = 200;

type WorkspaceTab = "revisions" | "jobs";

interface FileDraft {
  fileId: string;
  content: string;
  savedContent: string;
  version: number;
}

function fileCountLabel(count: number): string {
  return count === 1 ? "1 file" : `${count} files`;
}

export function WorkspacePage() {
  const { workspaceId = "" } = useParams<{ workspaceId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedFileId = searchParams.get("file");
  const tab: WorkspaceTab =
    searchParams.get("tab") === "jobs" ? "jobs" : "revisions";

  const { data, error, loading, reload, setData } = useApiQuery(
    async () => {
      const [workspace, files] = await Promise.all([
        getWorkspace(workspaceId),
        listFiles(workspaceId),
      ]);
      const [project, revisions, jobs] = await Promise.all([
        getProject(workspace.project_id),
        listRevisions(workspace.id),
        listJobs(workspace.id),
      ]);

      return { workspace, project, files, revisions, jobs };
    },
    [workspaceId],
  );

  const fileQuery = useApiQuery<WorkspaceFileDetail | null>(
    () =>
      selectedFileId
        ? getFile(workspaceId, selectedFileId)
        : Promise.resolve(null),
    [workspaceId, selectedFileId],
  );

  const [editingSettings, setEditingSettings] = useState(false);

  const [creatingRevision, setCreatingRevision] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const [fileKind, setFileKind] = useState<WorkspaceFileKind>("FILE");
  const [filePath, setFilePath] = useState("");
  const [fileContent, setFileContent] = useState("");
  const [fileFormError, setFileFormError] = useState<string | null>(null);
  const [creatingFile, setCreatingFile] = useState(false);
  const pathInputRef = useRef<HTMLInputElement>(null);

  const [deleteTarget, setDeleteTarget] = useState<WorkspaceFile | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [pendingFile, setPendingFile] = useState<WorkspaceFile | null>(null);

  const [draft, setDraft] = useState<FileDraft | null>(null);
  const [savingFileIds, setSavingFileIds] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [conflict, setConflict] = useState(false);
  const [fileMessage, setFileMessage] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const selectedFileIdRef = useRef(selectedFileId);
  selectedFileIdRef.current = selectedFileId;
  const resetDraftRef = useRef(false);

  useEffect(() => {
    const file = fileQuery.data;
    if (!file) {
      return;
    }

    // A background refresh must not throw away edits to the open file; only a
    // switch to another file, an explicit reload, or a save replaces the draft.
    const resetRequested = resetDraftRef.current;
    resetDraftRef.current = false;
    setDraft((current) =>
      !resetRequested &&
      current?.fileId === file.id &&
      current.content !== current.savedContent
        ? current
        : {
            fileId: file.id,
            content: file.content,
            savedContent: file.content,
            version: file.version,
          },
    );
    setConflict(false);
  }, [fileQuery.data]);

  useEffect(() => {
    setConflict(false);
    setFileMessage(null);
    setFileError(null);
  }, [selectedFileId]);

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    ...(data
      ? [
          {
            label: data.project.name,
            to: `/projects/${data.project.id}`,
          },
        ]
      : []),
    { label: data?.workspace.name ?? "Workspace" },
  ]);

  if (loading && !data) {
    return <LoadingState label="Loading workspace…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Workspace not found"
        description="This workspace may have been removed, or the link is incorrect."
        action={
          <Link className="button button--ghost button--small" to="/projects">
            Back to projects
          </Link>
        }
      />
    );
  }

  if (error) {
    return <ErrorState message={error.message} onRetry={reload} />;
  }

  if (!data) {
    return null;
  }

  const { workspace, project, files, revisions, jobs } = data;
  function handleRevisionCreated(sequence: number) {
    setActionError(null);
    setActionMessage(`Revision #${sequence} created.`);
    reload();
  }

  async function handleDownloadZip() {
    setActionError(null);
    setActionMessage(null);
    setDownloading(true);

    try {
      const blob = await downloadWorkspaceZip(workspaceId);
      const filename =
        workspace.name.replace(/[^a-z0-9._-]+/gi, "-").toLowerCase() ||
        "workspace";
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${filename}.zip`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setDownloading(false);
    }
  }

  function applySelection(fileId: string | null) {
    const params = new URLSearchParams(searchParams);
    if (fileId) {
      params.set("file", fileId);
    } else {
      params.delete("file");
    }
    setSearchParams(params, { replace: true });
  }

  function selectFile(file: WorkspaceFile) {
    if (file.id === selectedFileId) {
      return;
    }
    if (dirty) {
      setPendingFile(file);
      return;
    }
    applySelection(file.id);
  }

  function confirmDiscardAndSelect() {
    if (!pendingFile) {
      return;
    }
    applySelection(pendingFile.id);
    setPendingFile(null);
  }

  function clearFileSelection() {
    applySelection(null);
  }

  function handleCreateInDirectory(parentPath: string) {
    setFilePath(parentPath ? `${parentPath}/` : "");
    pathInputRef.current?.focus();
  }

  async function handleCreateFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedPath = filePath.trim();

    if (!trimmedPath) {
      setFileFormError("Path is required.");
      return;
    }

    setFileFormError(null);
    setCreatingFile(true);

    try {
      const created = await createFile(workspaceId, {
        path: trimmedPath,
        kind: fileKind,
        content: fileKind === "FILE" ? fileContent : null,
      });
      setFilePath("");
      setFileContent("");
      if (created.kind === "FILE") {
        selectFile(created);
      }
      reload();
    } catch (cause) {
      setFileFormError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setCreatingFile(false);
    }
  }

  function requestDelete(file: WorkspaceFile) {
    setDeleteError(null);
    setDeleteTarget(file);
  }

  function setFileSaving(fileId: string, saving: boolean) {
    setSavingFileIds((current) => {
      const next = new Set(current);
      if (saving) {
        next.add(fileId);
      } else {
        next.delete(fileId);
      }
      return next;
    });
  }

  async function handleSaveFile() {
    const file = fileQuery.data;
    if (
      !file ||
      !draft ||
      draft.fileId !== file.id ||
      savingFileIds.has(file.id) ||
      draft.content === draft.savedContent
    ) {
      return;
    }

    const savedFileId = file.id;
    const savedContent = draft.content;
    const savedVersion = draft.version;

    setFileSaving(savedFileId, true);
    setFileError(null);
    setFileMessage(null);

    try {
      const updated = await updateFile(workspaceId, savedFileId, {
        content: savedContent,
        expected_version: savedVersion,
      });
      setData((current) =>
        current
          ? {
              ...current,
              files: current.files.map((entry) =>
                entry.id === updated.id
                  ? {
                      ...entry,
                      path: updated.path,
                      language: updated.language,
                      size_bytes: updated.size_bytes,
                      version: updated.version,
                      updated_at: updated.updated_at,
                      updated_by_user_id: updated.updated_by_user_id,
                    }
                  : entry,
              ),
            }
          : current,
      );

      // The response may arrive after the user selected another file; only
      // apply it to the detail/editor state when the saved file is still open.
      if (selectedFileIdRef.current !== savedFileId) {
        return;
      }

      fileQuery.setData(updated);
      setDraft({
        fileId: updated.id,
        content: updated.content,
        savedContent: updated.content,
        version: updated.version,
      });
      setConflict(false);
      setFileMessage("File saved.");
    } catch (cause) {
      if (selectedFileIdRef.current !== savedFileId) {
        return;
      }

      if (cause instanceof ApiError && cause.status === 409) {
        setConflict(true);
        setFileError(
          "This file changed elsewhere. Reload to see the latest version.",
        );
      } else {
        setFileError(
          cause instanceof Error ? cause.message : "Something went wrong",
        );
      }
    } finally {
      setFileSaving(savedFileId, false);
    }
  }

  function handleReloadFile() {
    resetDraftRef.current = true;
    setConflict(false);
    setFileError(null);
    setFileMessage(null);
    fileQuery.reload();
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) {
      return;
    }

    setDeleting(true);
    setDeleteError(null);

    try {
      await deleteFile(workspaceId, deleteTarget.id);
      if (selectedFileId === deleteTarget.id) {
        clearFileSelection();
      }
      setDeleteTarget(null);
      reload();
    } catch (cause) {
      setDeleteError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setDeleting(false);
    }
  }

  function tabPath(target: WorkspaceTab): string {
    const params = new URLSearchParams(searchParams);
    params.set("tab", target);

    return `/workspaces/${workspaceId}?${params.toString()}`;
  }

  const dirty = draft !== null && draft.content !== draft.savedContent;

  let preview;
  if (!selectedFileId) {
    preview = (
      <EmptyState
        title="Select a file"
        description="Choose a file from the tree to inspect its metadata and content."
      />
    );
  } else if (fileQuery.loading) {
    preview = <LoadingState label="Loading file…" />;
  } else if (fileQuery.error instanceof ApiError && fileQuery.error.status === 404) {
    preview = (
      <EmptyState
        title="File not found"
        description="It may have been deleted. Choose another file from the tree."
        action={
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={clearFileSelection}
          >
            Clear selection
          </button>
        }
      />
    );
  } else if (fileQuery.error) {
    preview = (
      <ErrorState message={fileQuery.error.message} onRetry={fileQuery.reload} />
    );
  } else if (fileQuery.data) {
    const file = fileQuery.data;
    const savingCurrentFile = savingFileIds.has(file.id);
    preview = (
      <>
        <div className="workspace-preview__header">
          <h3 className="workspace-preview__path">{file.path}</h3>
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={() => requestDelete(file)}
          >
            Delete
          </button>
        </div>
        <dl className="meta-list">
          <div className="meta-list__item">
            <dt>Kind</dt>
            <dd>{file.kind === "DIR" ? "Folder" : "File"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Language</dt>
            <dd>{file.language ?? "Plain text"}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Size</dt>
            <dd>{formatBytes(file.size_bytes)}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Version</dt>
            <dd>{file.version}</dd>
          </div>
          <div className="meta-list__item">
            <dt>Updated</dt>
            <dd>{formatDateTime(file.updated_at)}</dd>
          </div>
        </dl>
        {file.kind === "FILE" &&
          (draft && draft.fileId === file.id ? (
            <div className="workspace-editor">
              <div className="workspace-editor__toolbar">
                <span
                  className={`workspace-editor__status${dirty ? " workspace-editor__status--dirty" : ""}`}
                  aria-live="polite"
                >
                  {savingCurrentFile
                    ? "Saving…"
                    : conflict
                      ? "Out of date"
                      : dirty
                        ? "Unsaved changes"
                        : "All changes saved"}
                </span>
                <button
                  className="button button--primary button--small"
                  type="button"
                  onClick={handleSaveFile}
                  disabled={savingCurrentFile || !dirty || conflict}
                >
                  {savingCurrentFile ? "Saving…" : "Save"}
                </button>
              </div>
              {fileMessage && <Banner tone="success">{fileMessage}</Banner>}
              {fileError && (
                <div className="workspace-editor__conflict">
                  <Banner tone={conflict ? "warning" : "error"}>
                    <span>{fileError}</span>
                    {conflict && (
                      <button
                        className="button button--ghost button--small"
                        type="button"
                        onClick={handleReloadFile}
                      >
                        Reload
                      </button>
                    )}
                  </Banner>
                </div>
              )}
              <CodeEditor
                key={file.id}
                value={draft.content}
                language={file.language ?? "PLAIN"}
                readOnly={savingCurrentFile}
                onChange={(value) =>
                  setDraft((current) =>
                    current ? { ...current, content: value } : current,
                  )
                }
              />
            </div>
          ) : (
            <LoadingState label="Preparing editor…" />
          ))}
      </>
    );
  }

  let revisionsContent;
  if (revisions.length === 0) {
    revisionsContent = (
      <EmptyState
        title="No revisions yet"
        description="Create a revision to snapshot the current files."
      />
    );
  } else {
    revisionsContent = (
      <ul className="workspace-list">
        {revisions.map((revision) => (
          <li key={revision.id}>
            <Link
              className="workspace-row"
              to={`/workspaces/${workspaceId}/revisions/${revision.id}`}
            >
              <span className="workspace-row__main">
                <span className="workspace-row__title">
                  Revision #{revision.sequence}
                </span>
                <span className="workspace-row__meta">
                  {revision.message ?? "No message"}
                </span>
              </span>
              <span className="workspace-row__meta">
                <span>{fileCountLabel(revision.file_count)}</span>
                <span>{formatDate(revision.created_at)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    );
  }

  let jobsContent;
  if (jobs.length === 0) {
    jobsContent = (
      <EmptyState
        title="No jobs yet"
        description="Compile, simulate, or synthesize a revision to see jobs here."
      />
    );
  } else {
    jobsContent = (
      <ul className="workspace-list">
        {jobs.map((job) => (
          <li key={job.id}>
            <Link className="workspace-row" to={`/jobs/${job.id}`}>
              <span className="workspace-row__main">
                <span className="workspace-row__title">
                  {job.job_type} · revision #{job.revision_sequence}
                </span>
                <span className="workspace-row__meta">
                  {job.tool_name}
                  {job.tool_version ? ` ${job.tool_version}` : ""}
                </span>
              </span>
              <span className="workspace-row__meta">
                <StatusBadge status={job.status} />
                <span>{formatDate(job.created_at)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <>
      <PageHeader
        title={workspace.name}
        description={workspace.description ?? undefined}
        actions={
          <>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={() => setEditingSettings(true)}
            >
              Settings
            </button>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={handleDownloadZip}
              disabled={downloading}
            >
              {downloading ? "Preparing ZIP…" : "Download ZIP"}
            </button>
            <button
              className="button button--primary button--small"
              type="button"
              onClick={() => setCreatingRevision(true)}
            >
              Create revision
            </button>
          </>
        }
      />

      {actionMessage && <Banner tone="success">{actionMessage}</Banner>}
      {actionError && <Banner tone="error">{actionError}</Banner>}

      <div className="workspace-layout">
        <section
          className="panel workspace-files"
          aria-labelledby="workspace-files-title"
        >
          <h2 className="panel__title" id="workspace-files-title">
            Files
          </h2>
          {files.length === 0 ? (
            <EmptyState
              title="No files yet"
              description="Create a file or folder to start building this workspace."
            />
          ) : (
            <FileTree
              files={files}
              selectedId={selectedFileId}
              onSelect={selectFile}
              onCreate={handleCreateInDirectory}
              onDelete={requestDelete}
            />
          )}

          <form className="file-create-form" onSubmit={handleCreateFile}>
            <label className="field">
              <span>Path</span>
              <input
                ref={pathInputRef}
                value={filePath}
                onChange={(event) => setFilePath(event.target.value)}
                placeholder="e.g. rtl/top.sv"
                required
              />
            </label>
            <label className="field">
              <span>Kind</span>
              <select
                value={fileKind}
                onChange={(event) =>
                  setFileKind(event.target.value as WorkspaceFileKind)
                }
              >
                <option value="FILE">File</option>
                <option value="DIR">Folder</option>
              </select>
            </label>
            {fileKind === "FILE" && (
              <label className="field file-create-form__wide">
                <span>Content</span>
                <textarea
                  value={fileContent}
                  onChange={(event) => setFileContent(event.target.value)}
                  placeholder="Optional"
                  rows={4}
                />
              </label>
            )}
            <div className="file-create-form__wide">
              <button
                className="button button--primary button--small"
                type="submit"
                disabled={creatingFile}
              >
                {creatingFile
                  ? "Creating…"
                  : fileKind === "FILE"
                    ? "Create file"
                    : "Create folder"}
              </button>
            </div>
          </form>
          {fileFormError && <Banner tone="error">{fileFormError}</Banner>}
        </section>

        <section
          className="panel workspace-preview"
          aria-labelledby="workspace-preview-title"
        >
          <h2 className="panel__title" id="workspace-preview-title">
            File preview
          </h2>
          {preview}
        </section>
      </div>

      <section aria-labelledby="workspace-activity-title">
        <h2 className="section-title" id="workspace-activity-title">
          Activity
        </h2>
        <nav className="tabs workspace-tabs" aria-label="Workspace activity">
          <Link
            className="tabs__link"
            to={tabPath("revisions")}
            aria-current={tab === "revisions" ? "page" : undefined}
          >
            Revisions
          </Link>
          <Link
            className="tabs__link"
            to={tabPath("jobs")}
            aria-current={tab === "jobs" ? "page" : undefined}
          >
            Jobs
          </Link>
        </nav>
        {tab === "revisions" ? revisionsContent : jobsContent}
      </section>

      <ConfirmDialog
        open={pendingFile !== null}
        title="Discard unsaved changes?"
        description={
          pendingFile
            ? `You have unsaved changes to this file. Opening ${pendingFile.path} discards them.`
            : undefined
        }
        confirmLabel="Discard"
        onConfirm={confirmDiscardAndSelect}
        onCancel={() => setPendingFile(null)}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget?.kind === "DIR" ? "Delete folder" : "Delete file"}
        description={
          deleteTarget
            ? `Delete ${deleteTarget.path}? This cannot be undone.`
            : undefined
        }
        confirmLabel="Delete"
        pending={deleting}
        error={deleteError}
        onConfirm={handleConfirmDelete}
        onCancel={() => {
          setDeleteTarget(null);
          setDeleteError(null);
        }}
      />

      <NewWorkspaceRevisionDialog
        workspaceId={workspaceId}
        open={creatingRevision}
        onOpenChange={setCreatingRevision}
        onCreated={handleRevisionCreated}
      />

      <EditWorkspaceDialog
        workspace={workspace}
        open={editingSettings}
        onOpenChange={setEditingSettings}
        onSaved={(updated) => {
          setData((current) =>
            current ? { ...current, workspace: updated } : current,
          );
          setActionMessage("Workspace settings saved.");
        }}
      />
    </>
  );
}
