import { Outlet, useLocation } from "react-router-dom";

import { TopBar } from "./shell/TopBar";

/** The workspace IDE manages its own height and scrolling. */
const FULL_BLEED_ROUTE = /^\/workspaces\/[^/]+$/;

export function AppShell() {
  const { pathname } = useLocation();
  const fullBleed = FULL_BLEED_ROUTE.test(pathname);

  return (
    <div className="app-shell">
      <TopBar />
      <main
        className={
          fullBleed ? "app-shell__main app-shell__main--full" : "app-shell__main"
        }
      >
        <Outlet />
      </main>
    </div>
  );
}
