import { useCallback, useState } from "react";

import { createJob } from "../services/jobs";
import {
  createRevision,
  getRevision,
  listFiles,
} from "../services/workspaces";
import type {
  Job,
  JobType,
  WorkspaceDetail,
  WorkspaceFile,
  WorkspaceRevisionDetail,
} from "../types";

/** True when the working copy is identical to a revision snapshot. */
export function matchesRevision(
  files: WorkspaceFile[],
  revision: WorkspaceRevisionDetail,
  workspace: WorkspaceDetail,
): boolean {
  if (
    revision.top_module !== workspace.top_module ||
    revision.simulation_top_module !== workspace.simulation_top_module ||
    revision.files.length !== files.length
  ) {
    return false;
  }

  const snapshot = new Map(revision.files.map((file) => [file.path, file]));
  return files.every((file) => {
    const entry = snapshot.get(file.path);
    return (
      entry !== undefined &&
      entry.kind === file.kind &&
      entry.language === file.language &&
      entry.size_bytes === file.size_bytes &&
      entry.sha256 === file.content_sha256
    );
  });
}

/**
 * Saves the working copy, reuses or creates a matching revision, and queues a job.
 *
 * The revision is reused only when every path, hash, and top module already
 * matches, so a run stays reproducible without piling up duplicate snapshots.
 */
export function useWorkspaceRun(
  workspaceId: string,
  workspace: WorkspaceDetail | null,
  latestRevisionId: string | null,
  saveDirtyTabs: () => Promise<void>,
) {
  const [running, setRunning] = useState<JobType | null>(null);

  const run = useCallback(
    async (jobType: JobType): Promise<Job> => {
      if (!workspace) {
        throw new Error("Workspace is not loaded");
      }

      setRunning(jobType);
      try {
        await saveDirtyTabs();

        const files = await listFiles(workspaceId);
        const latest = latestRevisionId
          ? await getRevision(workspaceId, latestRevisionId)
          : null;
        const revisionId =
          latest && matchesRevision(files, latest, workspace)
            ? latest.id
            : (
                await createRevision(workspaceId, {
                  message: `Run ${jobType}`,
                })
              ).id;

        return await createJob(workspaceId, {
          job_type: jobType,
          revision_id: revisionId,
        });
      } finally {
        setRunning(null);
      }
    },
    [latestRevisionId, saveDirtyTabs, workspace, workspaceId],
  );

  return { run, running };
}
