import { Link } from "react-router-dom";

import { StatusBadge } from "../StatusBadge";
import { EmptyState } from "../EmptyState";
import { Button } from "../ui/button";
import type { ModuleSummary } from "../../types";

function revisionLabel(count: number): string {
  return count === 1 ? "1 revision" : `${count} revisions`;
}

interface ModulesSectionProps {
  modules: ModuleSummary[];
  onNewModule: () => void;
}

/** The project's RTL modules, each linking to its revisions. */
export function ModulesSection({ modules, onNewModule }: ModulesSectionProps) {
  if (modules.length === 0) {
    return (
      <EmptyState
        title="No modules yet"
        description="Register a module to start tracking its revisions."
        action={
          <Button variant="outline" onClick={onNewModule}>
            New module
          </Button>
        }
      />
    );
  }

  return (
    <ul className="module-list">
      {modules.map((module) => (
        <li className="module-card" key={module.id}>
          <div className="module-card__main">
            <h3 className="module-card__name">
              <Link to={`/modules/${module.id}`}>{module.name}</Link>
            </h3>
            <p className="module-card__description">
              {module.description ?? "No description"}
            </p>
          </div>
          <div className="module-card__meta">
            <StatusBadge status={module.status} />
            <span className="module-card__revisions">
              {revisionLabel(module.revision_count)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  );
}
