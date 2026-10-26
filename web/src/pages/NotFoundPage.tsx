import { Link } from "react-router-dom";

import { EmptyState } from "../components/EmptyState";
import { useAuth } from "../stores/auth";

export function NotFoundPage() {
  const { status } = useAuth();

  return (
    <div className="not-found">
      <EmptyState
        title="Page not found"
        description="The page you are looking for does not exist or has moved."
        action={
          <div className="not-found__actions">
            <Link className="button button--primary button--small" to="/">
              Go home
            </Link>
            {status === "authenticated" && (
              <Link
                className="button button--ghost button--small"
                to="/projects"
              >
                Projects
              </Link>
            )}
          </div>
        }
      />
    </div>
  );
}
