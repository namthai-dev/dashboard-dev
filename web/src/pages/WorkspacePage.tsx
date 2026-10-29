import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams, useNavigate } from "react-router-dom";

import { Banner } from "../components/Banner";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EditWorkspaceDialog } from "../components/create/EditWorkspaceDialog";
import { NewEntryDialog } from "../components/create/NewEntryDialog";
import { NewHandoffDialog } from "../components/create/NewHandoffDialog";
import { NewWorkspaceRevisionDialog } from "../components/create/NewWorkspaceRevisionDialog";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { EditorPane } from "../components/workspace/EditorPane";
import { EditorTabs } from "../components/workspace/EditorTabs";
import {
  WorkspaceActivityBar,
  type WorkspacePanel,
} from "../components/workspace/WorkspaceActivityBar";
import { WorkspaceExplorer } from "../components/workspace/WorkspaceExplorer";
import { WorkspaceJobPanel } from "../components/workspace/WorkspaceJobPanel";
import {
  JobsPanel,
  RevisionsPanel,
} from "../components/workspace/SidePanels";
import { WorkspaceStatusBar } from "../components/workspace/WorkspaceStatusBar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../components/ui/dropdown-menu";
import { useApiQuery } from "../hooks/useApiQuery";
import { useHotkeys } from "../hooks/useHotkeys";
import { useResizableExplorer } from "../hooks/useResizableExplorer";
import { useWorkspaceRun } from "../hooks/useWorkspaceRun";
import { useWorkspaceTabs } from "../hooks/useWorkspaceTabs";
import { ApiError } from "../services/http";
import { listJobs } from "../services/jobs";
import { getProject } from "../services/projects";
import {
  deleteFile,
  downloadWorkspaceZip,
  getRelease,
  getWorkspace,
  listFiles,
  listRevisions,
  publishRevision,
} from "../services/workspaces";
import { useBreadcrumbs } from "../stores/breadcrumbs";
import type {
  DeliverableEnvelope,
  JobType,
  WorkspaceFile,
  WorkspaceFileKind,
} from "../types";

const PANELS: WorkspacePanel[] = ["explorer", "revisions", "jobs"];

function parsePanel(value: string | null): WorkspacePanel {
  return PANELS.includes(value as WorkspacePanel)
    ? (value as WorkspacePanel)
    : "explorer";
}

export function WorkspacePage() {
  const { workspaceId = "" } = useParams<{ workspaceId: string }>();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const panel = parsePanel(searchParams.get("panel"));
  const selectedFileId = searchParams.get("file");
  const jobId = searchParams.get("job");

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
      const latest = workspace.latest_revision;
      let release: DeliverableEnvelope | null = null;
      if (latest) {
        try {
          release = await getRelease(workspace.id, latest.id);
        } catch (cause) {
          if (!(cause instanceof ApiError && cause.status === 404)) {
            throw cause;
          }
        }
      }

      return { workspace, project, files, revisions, jobs, release };
    },
    [workspaceId],
  );

  const tabs = useWorkspaceTabs(workspaceId);
  const { open: openTab, activeTab, activeId, dirtyIds } = tabs;

  const [filter, setFilter] = useState("");
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [selectedDirectoryId, setSelectedDirectoryId] = useState<string | null>(
    null,
  );

  const [editingSettings, setEditingSettings] = useState(false);
  const [creatingRevision, setCreatingRevision] = useState(false);
  const [entryKind, setEntryKind] = useState<WorkspaceFileKind | null>(null);
  const [entryParent, setEntryParent] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<WorkspaceFile | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [closingTabId, setClosingTabId] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [handoffOpen, setHandoffOpen] = useState(false);
  const explorer = useResizableExplorer(`ws:${workspaceId}:explorerWidth`);

  const files = useMemo(() => data?.files ?? [], [data?.files]);
  const selectedDirectory =
    files.find((file) => file.id === selectedDirectoryId) ?? null;

  const saveDirtyTabs = useCallback(async () => {
    for (const fileId of dirtyIds) {
      await tabs.save(fileId);
    }
  }, [dirtyIds, tabs]);

  const { run, running } = useWorkspaceRun(
    workspaceId,
    data?.workspace ?? null,
    data?.workspace.latest_revision?.id ?? null,
    saveDirtyTabs,
  );

  const runningJobs = (data?.jobs ?? []).filter(
    (job) => job.status === "QUEUED" || job.status === "RUNNING",
  ).length;

  useBreadcrumbs([
    { label: "Projects", to: "/projects" },
    ...(data
      ? [{ label: data.project.name, to: `/projects/${data.project.id}` }]
      : []),
    { label: data?.workspace.name ?? "Workspace" },
  ]);

  useEffect(() => {
    if (!selectedFileId || activeId === selectedFileId) {
      return;
    }

    const file = files.find((candidate) => candidate.id === selectedFileId);
    if (file) {
      void openTab(file);
    }
  }, [activeId, files, openTab, selectedFileId]);

  function updateParams(changes: Record<string, string | null>) {
    const params = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) {
        params.delete(key);
      } else {
        params.set(key, value);
      }
    }
    setSearchParams(params, { replace: true });
  }

  function selectFile(file: WorkspaceFile) {
    if (file.kind === "DIR") {
      setSelectedDirectoryId(file.id);
      toggleDirectory(file.path);
      return;
    }

    setSelectedDirectoryId(null);
    updateParams({ file: file.id });
  }

  function toggleDirectory(path: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  }

  function closeTab(fileId: string) {
    tabs.close(fileId);
    if (fileId === selectedFileId) {
      updateParams({ file: null });
    }
  }

  function requestCloseTab(fileId: string) {
    if (dirtyIds.has(fileId)) {
      setClosingTabId(fileId);
      return;
    }

    closeTab(fileId);
  }

  async function handleSave() {
    if (!activeTab) {
      return;
    }

    setFileError(null);
    try {
      await tabs.save(activeTab.fileId);
      setMessage("Saved.");
    } catch (cause) {
      setFileError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    }
  }

  async function handleRun(jobType: JobType) {
    setFileError(null);
    try {
      const job = await run(jobType);
      updateParams({ job: job.id });
      reload();
    } catch (cause) {
      setFileError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) {
      return;
    }

    setDeleteError(null);
    setDeleting(true);

    try {
      await deleteFile(workspaceId, deleteTarget.id);
      if (deleteTarget.id === selectedFileId) {
        closeTab(deleteTarget.id);
      }
      if (deleteTarget.id === selectedDirectoryId) {
        setSelectedDirectoryId(null);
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

  async function handleDownloadZip() {
    setDownloading(true);
    setFileError(null);

    try {
      const blob = await downloadWorkspaceZip(workspaceId);
      const name =
        data?.workspace.name.replace(/[^a-z0-9._-]+/gi, "-").toLowerCase() ||
        "workspace";
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${name}.zip`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setFileError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setDownloading(false);
    }
  }

  async function handlePublish() {
    const revisionId = data?.workspace.latest_revision?.id;
    if (!revisionId) {
      return;
    }

    setPublishing(true);
    setFileError(null);
    setMessage(null);
    try {
      const envelope = await publishRevision(workspaceId, revisionId);
      setData((current) =>
        current ? { ...current, release: envelope } : current,
      );
      setMessage(
        `Revision #${data?.workspace.latest_revision?.sequence} published.`,
      );
    } catch (cause) {
      setFileError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setPublishing(false);
    }
  }

  useHotkeys(
    useMemo(
      () => ({
        "mod+s": () => {
          void handleSave();
        },
        "alt+w": () => {
          if (activeTab) {
            requestCloseTab(activeTab.fileId);
          }
        },
        "mod+b": () =>
          updateParams({ panel: panel === "explorer" ? null : "explorer" }),
        "mod+j": () =>
          updateParams({ job: jobId ? null : data?.jobs[0]?.id ?? null }),
      }),
      [activeTab, data?.jobs, jobId, panel, searchParams],
    ),
  );

  if (loading && !data) {
    return <LoadingState label="Loading workspace…" />;
  }

  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyState
        title="Workspace not found"
        description="This workspace may have been removed, or the link is incorrect."
      />
    );
  }

  if (error) {
    return <ErrorState message={error.message} onRetry={reload} />;
  }

  if (!data) {
    return null;
  }

  const { workspace, revisions, jobs } = data;
  const saving = tabs.tabs.some((tab) => tab.saving);
  const saveState = activeTab
    ? activeTab.conflict
      ? "conflict"
      : activeTab.content !== activeTab.savedContent
        ? "unsaved"
        : "saved"
    : "idle";

  return (
    <div className="workspace-ide">
      <header className="workspace-bar">
        <div className="workspace-bar__identity">
          <h1 className="workspace-bar__name">{workspace.name}</h1>
          {workspace.top_module && (
            <span className="workspace-bar__badge">
              top: {workspace.top_module}
            </span>
          )}
        </div>
        <div className="workspace-bar__actions">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                className="shell-button"
                type="button"
                disabled={
                  running !== null || saving || saveState === "conflict"
                }
              >
                {running ? `Running ${running.toLowerCase()}…` : "Run"}
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                disabled={running !== null}
                onSelect={() => void handleRun("COMPILE")}
              >
                Compile
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={running !== null}
                onSelect={() => void handleRun("SIMULATE")}
              >
                Simulate
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={running !== null || workspace.top_module === null}
                onSelect={() => void handleRun("SYNTHESIZE")}
              >
                Synthesize
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                className="shell-button"
                type="button"
                disabled={publishing}
              >
                {publishing ? "Publishing…" : "Deliver"}
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                disabled={!workspace.latest_revision || publishing}
                onSelect={() => void handlePublish()}
              >
                Publish latest revision
              </DropdownMenuItem>
              <DropdownMenuItem
                disabled={!data.release}
                onSelect={() => setHandoffOpen(true)}
              >
                Hand off release
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <button
            className="shell-button"
            type="button"
            onClick={() => setEditingSettings(true)}
          >
            Settings
          </button>
          <button
            className="shell-button"
            type="button"
            onClick={() => setCreatingRevision(true)}
          >
            New revision
          </button>
          <button
            className="shell-button"
            type="button"
            onClick={handleDownloadZip}
            disabled={downloading}
          >
            {downloading ? "Preparing ZIP…" : "Download ZIP"}
          </button>
          <span className="workspace-bar__hints">
            Ctrl/Cmd+S save · Alt+W close
          </span>
        </div>
      </header>

      {message && <Banner tone="success">{message}</Banner>}
      {fileError && <Banner tone="error">{fileError}</Banner>}

      <div className="workspace-ide__body">
        <WorkspaceActivityBar
          panel={panel}
          onChange={(next) => updateParams({ panel: next })}
        />

        {panel === "explorer" && (
          <div className="explorer-shell" style={{ width: explorer.width }}>
            <WorkspaceExplorer
            files={files}
            selectedFileId={selectedFileId}
            selectedDirectory={selectedDirectory}
            expanded={expanded}
            filter={filter}
            onFilterChange={setFilter}
            onSelect={selectFile}
            onToggle={toggleDirectory}
            onNewFile={() => {
              setEntryParent(selectedDirectory?.path ?? "");
              setEntryKind("FILE");
            }}
            onNewFolder={() => {
              setEntryParent(selectedDirectory?.path ?? "");
              setEntryKind("DIR");
            }}
              onDelete={setDeleteTarget}
            />
            <div
              className="explorer-shell__handle"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize explorer"
              tabIndex={0}
              onPointerDown={explorer.onPointerDown}
              onPointerMove={explorer.onPointerMove}
              onPointerUp={explorer.onPointerUp}
              onKeyDown={explorer.onKeyDown}
            />
          </div>
        )}

        {panel === "revisions" && (
          <RevisionsPanel
            workspaceId={workspaceId}
            revisions={revisions}
            onCreate={() => setCreatingRevision(true)}
          />
        )}

        {panel === "jobs" && (
          <JobsPanel
            jobs={jobs}
            selectedJobId={jobId}
            onOpen={(id) => updateParams({ job: id })}
          />
        )}

        <div className="workspace-ide__editor">
          <EditorTabs
            tabs={tabs.tabs}
            activeId={tabs.activeId}
            dirtyIds={dirtyIds}
            onActivate={(fileId) => updateParams({ file: fileId })}
            onClose={requestCloseTab}
          />
          <EditorPane
            tab={activeTab}
            selectedDirectory={selectedDirectory}
            onChange={(value) => {
              if (activeTab) {
                tabs.updateContent(activeTab.fileId, value);
              }
            }}
            onSave={handleSave}
            onReload={() => {
              if (activeTab) {
                void tabs.reload(activeTab.fileId);
              }
            }}
            saveError={fileError}
          />
        </div>
      </div>

      {jobId && (
        <WorkspaceJobPanel
          jobId={jobId}
          onClose={() => updateParams({ job: null })}
        />
      )}

      <WorkspaceStatusBar
        workspaceName={workspace.name}
        fileCount={workspace.file_count}
        latestRevision={workspace.latest_revision?.sequence ?? null}
        language={activeTab?.language ?? null}
        saveState={saveState}
        runningJobs={runningJobs}
        onOpenJobs={() => updateParams({ panel: "jobs" })}
      />

      <NewEntryDialog
        key={`${entryKind}-${entryParent}`}
        workspaceId={workspaceId}
        open={entryKind !== null}
        kind={entryKind ?? "FILE"}
        initialPath={entryParent ? `${entryParent}/` : ""}
        onOpenChange={(next) => {
          if (!next) {
            setEntryKind(null);
          }
        }}
        onCreated={(fileId) => {
          reload();
          updateParams({ file: fileId });
        }}
      />

      <NewWorkspaceRevisionDialog
        workspaceId={workspaceId}
        open={creatingRevision}
        onOpenChange={setCreatingRevision}
        onCreated={(sequence) => {
          setMessage(`Revision #${sequence} created.`);
          reload();
        }}
      />

      <EditWorkspaceDialog
        workspace={workspace}
        open={editingSettings}
        onOpenChange={setEditingSettings}
        onSaved={(updated) => {
          setData((current) =>
            current ? { ...current, workspace: updated } : current,
          );
          setMessage("Workspace settings saved.");
        }}
      />

      {data.release && (
        <NewHandoffDialog
          deliverableKind="HDL_REVISION"
          deliverableId={data.release.deliverable_id}
          projectId={data.release.project_id}
          deliverable={data.release}
          open={handoffOpen}
          onOpenChange={setHandoffOpen}
          onCreated={(handoffId) => navigate(`/handoffs/${handoffId}`)}
        />
      )}

      <ConfirmDialog
        open={closingTabId !== null}
        title="Discard unsaved changes?"
        description="This file has unsaved changes. Closing the tab discards them."
        confirmLabel="Discard"
        onConfirm={() => {
          if (closingTabId) {
            closeTab(closingTabId);
          }
          setClosingTabId(null);
        }}
        onCancel={() => setClosingTabId(null)}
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
    </div>
  );
}
