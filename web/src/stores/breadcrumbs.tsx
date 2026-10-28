import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useLocation } from "react-router-dom";

export interface Crumb {
  label: string;
  to?: string;
}

interface StoredTrail {
  pathname: string;
  crumbs: Crumb[];
}

interface BreadcrumbState {
  trail: StoredTrail | null;
  setTrail: (trail: StoredTrail | null) => void;
}

const BreadcrumbContext = createContext<BreadcrumbState | null>(null);

export function BreadcrumbProvider({ children }: { children: ReactNode }) {
  const [trail, setTrail] = useState<StoredTrail | null>(null);
  const value = useMemo<BreadcrumbState>(() => ({ trail, setTrail }), [trail]);

  return (
    <BreadcrumbContext.Provider value={value}>
      {children}
    </BreadcrumbContext.Provider>
  );
}

/** Fallback labels for routes whose page has not registered a trail yet. */
const ROUTE_FALLBACKS: [RegExp, string][] = [
  [/^\/projects$/, "Projects"],
  [/^\/projects\/[^/]+$/, "Project"],
  [/^\/workspaces\/[^/]+$/, "Workspace"],
  [/^\/workspaces\/[^/]+\/revisions\/[^/]+$/, "Revision"],
  [/^\/modules\/[^/]+$/, "Module"],
  [/^\/jobs\/[^/]+$/, "Job"],
  [/^\/revisions\/[^/]+$/, "Revision"],
  [/^\/handoffs$/, "Handoffs"],
  [/^\/handoffs\/[^/]+$/, "Handoff"],
];

function fallbackCrumb(pathname: string): Crumb[] {
  const match = ROUTE_FALLBACKS.find(([pattern]) => pattern.test(pathname));

  return [{ label: match ? match[1] : "Dashboard" }];
}

/**
 * Registers this page's breadcrumb trail with the shell.
 *
 * The shell only renders a stored trail while its pathname still matches the
 * current location, so a page that unmounts without cleanup can never leave a
 * stale trail behind.
 */
export function useBreadcrumbs(crumbs: Crumb[]): void {
  const { setTrail } = useBreadcrumbContext();
  const { pathname } = useLocation();
  const key = JSON.stringify(crumbs);

  useEffect(() => {
    setTrail({ pathname, crumbs: JSON.parse(key) as Crumb[] });

    return () => setTrail(null);
  }, [key, pathname, setTrail]);
}

export function useBreadcrumbTrail(): Crumb[] | null {
  const { trail } = useBreadcrumbContext();
  const { pathname } = useLocation();

  return trail && trail.pathname === pathname ? trail.crumbs : null;
}

function useBreadcrumbContext(): BreadcrumbState {
  const context = useContext(BreadcrumbContext);

  if (context === null) {
    throw new Error("Breadcrumbs must be used within a BreadcrumbProvider");
  }

  return context;
}

export { fallbackCrumb };
