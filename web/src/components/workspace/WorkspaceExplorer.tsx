import { Download, FilePlus2, FolderPlus, Search, Settings } from "lucide-react";

import { Button } from "../ui/button";
import { Input } from "../ui/input";
import { FileTree } from "./FileTree";
import type { WorkspaceFile } from "../../types";

interface WorkspaceExplorerProps {
  files: WorkspaceFile[];
  selectedFileId: string | null;
  selectedDirectory: WorkspaceFile | null;
  expanded: ReadonlySet<string>;
  filter: string;
  onFilterChange: (value: string) => void;
  onSelect: (file: WorkspaceFile) => void;
  onToggle: (path: string) => void;
  onNewFile: () => void;
  onNewFolder: () => void;
  onDelete: (file: WorkspaceFile) => void;
}

/** Explorer panel: actions, filter, and the file tree. */
export function WorkspaceExplorer({
  files,
  selectedFileId,
  selectedDirectory,
  expanded,
  filter,
  onFilterChange,
  onSelect,
  onToggle,
  onNewFile,
  onNewFolder,
  onDelete,
}: WorkspaceExplorerProps) {
  return (
    <div className="explorer">
      <div className="explorer__header">
        <h2 className="explorer__title">Explorer</h2>
        <div className="explorer__actions">
          <button
            className="explorer__icon"
            type="button"
            aria-label="New file"
            title="New file"
            onClick={onNewFile}
          >
            <FilePlus2 size={15} />
          </button>
          <button
            className="explorer__icon"
            type="button"
            aria-label="New folder"
            title="New folder"
            onClick={onNewFolder}
          >
            <FolderPlus size={15} />
          </button>
        </div>
      </div>

      <label className="explorer__filter">
        <Search size={13} aria-hidden="true" />
        <Input
          value={filter}
          onChange={(event) => onFilterChange(event.target.value)}
          placeholder="Filter files"
          aria-label="Filter files"
        />
      </label>

      {selectedDirectory && (
        <div className="explorer__selected">
          <span title={selectedDirectory.path}>{selectedDirectory.path}</span>
          <Button
            variant="ghost"
            size="sm"
            type="button"
            onClick={() => onDelete(selectedDirectory)}
          >
            Delete
          </Button>
        </div>
      )}

      <div className="explorer__tree">
        <FileTree
          files={files}
          selectedId={selectedFileId}
          expanded={expanded}
          filter={filter}
          onSelect={onSelect}
          onToggle={onToggle}
        />
      </div>
    </div>
  );
}

export { Download, Settings };
