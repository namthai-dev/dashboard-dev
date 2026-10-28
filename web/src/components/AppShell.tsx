import { NavLink, Outlet } from "react-router-dom";

import { useAuth } from "../stores/auth";
import { Logo } from "./Logo";
import { ThemeToggle } from "./shell/ThemeToggle";

function linkClass({ isActive }: { isActive: boolean }): string {
  return isActive
    ? "app-shell__link app-shell__link--active"
    : "app-shell__link";
}

export function AppShell() {
  const { user, signOut } = useAuth();

  return (
    <div className="app-shell">
      <aside className="app-shell__sidebar">
        <Logo />
        <nav className="app-shell__nav" aria-label="Dashboard">
          <NavLink to="/projects" className={linkClass}>
            Projects
          </NavLink>
          <NavLink to="/handoffs" className={linkClass}>
            Handoffs
          </NavLink>
        </nav>
        <div className="app-shell__account">
          <span className="app-shell__email" title={user?.email}>
            {user?.email}
          </span>
          <ThemeToggle />
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={signOut}
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="app-shell__main">
        <Outlet />
      </main>
    </div>
  );
}
