import { Clock3, FolderTree, Terminal } from "lucide-react";

export type WorkspacePanel = "explorer" | "revisions" | "jobs";

interface WorkspaceActivityBarProps {
  panel: WorkspacePanel;
  onChange: (panel: WorkspacePanel) => void;
}

const ITEMS: { id: WorkspacePanel; label: string; icon: typeof FolderTree }[] = [
  { id: "explorer", label: "Explorer", icon: FolderTree },
  { id: "revisions", label: "Revisions", icon: Clock3 },
  { id: "jobs", label: "Jobs", icon: Terminal },
];

/** Narrow rail selecting the active side panel. */
export function WorkspaceActivityBar({
  panel,
  onChange,
}: WorkspaceActivityBarProps) {
  return (
    <nav className="activity-bar" aria-label="Workspace panels">
      {ITEMS.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          className={`activity-bar__item${panel === id ? " activity-bar__item--active" : ""}`}
          type="button"
          aria-label={label}
          aria-pressed={panel === id}
          title={label}
          onClick={() => onChange(id)}
        >
          <Icon size={18} strokeWidth={1.8} />
        </button>
      ))}
    </nav>
  );
}
