import { X } from "lucide-react";

import type { EditorTab } from "../../hooks/useWorkspaceTabs";

interface EditorTabsProps {
  tabs: EditorTab[];
  activeId: string | null;
  dirtyIds: ReadonlySet<string>;
  onActivate: (fileId: string) => void;
  onClose: (fileId: string) => void;
}

function basename(path: string): string {
  return path.split("/").at(-1) ?? path;
}

/** Tab strip for the currently open workspace files. */
export function EditorTabs({
  tabs,
  activeId,
  dirtyIds,
  onActivate,
  onClose,
}: EditorTabsProps) {
  if (tabs.length === 0) {
    return null;
  }

  return (
    <div className="editor-tabs" role="tablist" aria-label="Open files">
      {tabs.map((tab) => {
        const active = tab.fileId === activeId;

        return (
          <div
            className={`editor-tabs__tab${active ? " editor-tabs__tab--active" : ""}`}
            key={tab.fileId}
          >
            <button
              className="editor-tabs__label"
              type="button"
              role="tab"
              aria-selected={active}
              title={tab.path}
              onClick={() => onActivate(tab.fileId)}
            >
              {basename(tab.path)}
              {dirtyIds.has(tab.fileId) && (
                <span className="editor-tabs__dirty" aria-label="Unsaved">
                  ●
                </span>
              )}
            </button>
            <button
              className="editor-tabs__close"
              type="button"
              aria-label={`Close ${basename(tab.path)}`}
              onClick={() => onClose(tab.fileId)}
            >
              <X size={12} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
