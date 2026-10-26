import { Link } from "react-router-dom";

import { useAuth } from "../stores/auth";
import { Logo } from "./Logo";

export function NavBar() {
  const { status, user, signOut } = useAuth();

  return (
    <header className="nav">
      <div className="container nav__inner">
        <Logo />
        <nav className="nav__links" aria-label="Primary">
          <a href="#flow">Flow</a>
          <a href="#features">Features</a>
          {status === "authenticated" ? (
            <>
              <Link to="/projects">Open dashboard</Link>
              <span className="nav__user" title={user?.email}>
                {user?.email}
              </span>
              <button
                className="button button--ghost button--small"
                type="button"
                onClick={signOut}
              >
                Sign out
              </button>
            </>
          ) : (
            <>
              <Link to="/signin">Sign in</Link>
              <Link className="button button--primary button--small" to="/signup">
                Get started
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
