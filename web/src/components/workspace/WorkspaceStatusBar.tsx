interface WorkspaceStatusBarProps {
  workspaceName: string;
  fileCount: number;
  latestRevision: number | null;
  language: string | null;
  saveState: "saved" | "unsaved" | "conflict" | "idle";
  runningJobs: number;
  onOpenJobs: () => void;
}

const SAVE_LABELS = {
  saved: "All changes saved",
  unsaved: "Unsaved changes",
  conflict: "Out of date",
  idle: "No file open",
} as const;

/** Bottom status line: workspace facts, editor state, and running jobs. */
export function WorkspaceStatusBar({
  workspaceName,
  fileCount,
  latestRevision,
  language,
  saveState,
  runningJobs,
  onOpenJobs,
}: WorkspaceStatusBarProps) {
  return (
    <footer className="status-bar">
      <div className="status-bar__group">
        <span className="status-bar__item">{workspaceName}</span>
        <span className="status-bar__item">
          {fileCount} {fileCount === 1 ? "file" : "files"}
        </span>
        {latestRevision !== null && (
          <span className="status-bar__item">rev #{latestRevision}</span>
        )}
      </div>
      <div className="status-bar__group">
        {language && <span className="status-bar__item">{language}</span>}
        <span
          className={`status-bar__item status-bar__item--${saveState}`}
          aria-live="polite"
        >
          {SAVE_LABELS[saveState]}
        </span>
        {runningJobs > 0 && (
          <button
            className="status-bar__button"
            type="button"
            onClick={onOpenJobs}
          >
            {runningJobs} running
          </button>
        )}
      </div>
    </footer>
  );
}
