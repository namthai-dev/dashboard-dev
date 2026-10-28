import { FolderOpen } from "lucide-react";

import { Banner } from "../Banner";
import { Button } from "../ui/button";
import { CodeEditor } from "../CodeEditor";
import type { EditorTab } from "../../hooks/useWorkspaceTabs";
import type { WorkspaceFile } from "../../types";

interface EditorPaneProps {
  tab: EditorTab | null;
  selectedDirectory: WorkspaceFile | null;
  onChange: (value: string) => void;
  onSave: () => void;
  onReload: () => void;
  saveError: string | null;
}

/** The editor surface: the active draft, or a placeholder. */
export function EditorPane({
  tab,
  selectedDirectory,
  onChange,
  onSave,
  onReload,
  saveError,
}: EditorPaneProps) {
  if (!tab) {
    return (
      <div className="editor-pane editor-pane--empty">
        {selectedDirectory ? (
          <>
            <FolderOpen size={28} aria-hidden="true" />
            <p className="editor-pane__title">{selectedDirectory.path}</p>
            <p className="editor-pane__hint">
              Folder selected. Open a file to edit it.
            </p>
          </>
        ) : (
          <>
            <p className="editor-pane__title">No file open</p>
            <p className="editor-pane__hint">
              Choose a file from the explorer to start editing.
            </p>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="editor-pane">
      {tab.conflict && (
        <Banner tone="warning">
          <span>This file changed elsewhere. Reload to see the latest version.</span>
          <Button variant="ghost" size="sm" type="button" onClick={onReload}>
            Reload
          </Button>
        </Banner>
      )}
      {saveError && !tab.conflict && <Banner tone="error">{saveError}</Banner>}

      <div className="editor-pane__body">
        <CodeEditor
          key={tab.fileId}
          value={tab.content}
          language={tab.language ?? "PLAIN"}
          readOnly={tab.saving}
          onChange={onChange}
        />
      </div>

      <div className="editor-pane__actions">
        <Button
          size="sm"
          type="button"
          onClick={onSave}
          disabled={tab.saving || tab.conflict || tab.content === tab.savedContent}
        >
          {tab.saving ? "Saving…" : "Save"}
        </Button>
      </div>
    </div>
  );
}
