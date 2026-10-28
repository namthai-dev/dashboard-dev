import { Logo } from "../Logo";
import { AppBreadcrumbs } from "./AppBreadcrumbs";
import { HandoffBell } from "./HandoffBell";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenu } from "./UserMenu";

/** Sticky application header: identity and trail on the left, actions right. */
export function TopBar() {
  return (
    <header className="top-bar">
      <div className="top-bar__left">
        <Logo to="/projects" />
        <span className="top-bar__divider" aria-hidden="true" />
        <AppBreadcrumbs />
      </div>
      <div className="top-bar__right">
        <HandoffBell />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
