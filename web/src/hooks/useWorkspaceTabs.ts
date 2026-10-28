import { useCallback, useState } from "react";

import { ApiError } from "../services/http";
import { getFile, updateFile } from "../services/workspaces";
import type { WorkspaceFile, WorkspaceFileDetail } from "../types";

export interface EditorTab {
  fileId: string;
  path: string;
  language: WorkspaceFileDetail["language"];
  content: string;
  savedContent: string;
  version: number;
  conflict: boolean;
  saving: boolean;
}

function isDirty(tab: EditorTab): boolean {
  return tab.content !== tab.savedContent;
}

/**
 * Holds the open editor tabs, their drafts, and their save state.
 *
 * Drafts live here rather than in the editor component so switching tabs does
 * not discard unsaved edits.
 */
export function useWorkspaceTabs(workspaceId: string) {
  const [tabs, setTabs] = useState<EditorTab[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);

  const activeTab = tabs.find((tab) => tab.fileId === activeId) ?? null;
  const dirtyIds = new Set(tabs.filter(isDirty).map((tab) => tab.fileId));

  const patchTab = useCallback(
    (fileId: string, patch: Partial<EditorTab>) => {
      setTabs((current) =>
        current.map((tab) =>
          tab.fileId === fileId ? { ...tab, ...patch } : tab,
        ),
      );
    },
    [],
  );

  /** Opens a file as a tab, or activates it if it is already open. */
  const open = useCallback(
    async (file: WorkspaceFile) => {
      const alreadyOpen = tabs.some((tab) => tab.fileId === file.id);
      if (alreadyOpen) {
        setActiveId(file.id);
        return;
      }

      setActiveId(file.id);
      const detail = await getFile(workspaceId, file.id);
      setTabs((current) =>
        current.some((tab) => tab.fileId === detail.id)
          ? current
          : [
              ...current,
              {
                fileId: detail.id,
                path: detail.path,
                language: detail.language,
                content: detail.content,
                savedContent: detail.content,
                version: detail.version,
                conflict: false,
                saving: false,
              },
            ],
      );
    },
    [tabs, workspaceId],
  );

  const activate = useCallback((fileId: string) => {
    setActiveId(fileId);
  }, []);

  const close = useCallback(
    (fileId: string) => {
      setTabs((current) => {
        const remaining = current.filter((tab) => tab.fileId !== fileId);
        setActiveId((active) => {
          if (active !== fileId) {
            return active;
          }

          return remaining.at(-1)?.fileId ?? null;
        });

        return remaining;
      });
    },
    [],
  );

  const updateContent = useCallback(
    (fileId: string, value: string) => patchTab(fileId, { content: value }),
    [patchTab],
  );

  const save = useCallback(
    async (fileId: string) => {
      const tab = tabs.find((candidate) => candidate.fileId === fileId);
      if (!tab || !isDirty(tab) || tab.saving) {
        return;
      }

      patchTab(fileId, { saving: true });

      try {
        const updated = await updateFile(workspaceId, fileId, {
          content: tab.content,
          expected_version: tab.version,
        });
        patchTab(fileId, {
          savedContent: updated.content,
          version: updated.version,
          saving: false,
          conflict: false,
        });
      } catch (cause) {
        const stale =
          cause instanceof ApiError &&
          cause.status === 409 &&
          cause.message.toLowerCase().includes("version");
        patchTab(fileId, {
          saving: false,
          conflict: stale,
        });
        throw cause;
      }
    },
    [patchTab, tabs, workspaceId],
  );

  const reload = useCallback(
    async (fileId: string) => {
      const detail = await getFile(workspaceId, fileId);
      patchTab(fileId, {
        content: detail.content,
        savedContent: detail.content,
        version: detail.version,
        conflict: false,
      });
    },
    [patchTab, workspaceId],
  );

  return {
    tabs,
    activeTab,
    activeId,
    dirtyIds,
    open,
    activate,
    close,
    updateContent,
    save,
    reload,
  };
}
