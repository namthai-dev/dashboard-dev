import { Fragment } from "react";
import { Link, useLocation } from "react-router-dom";

import {
  fallbackCrumb,
  useBreadcrumbTrail,
  type Crumb,
} from "../../stores/breadcrumbs";

/**
 * Renders the current page's breadcrumb trail.
 *
 * Falls back to a route-derived label when the mounted page has not registered
 * a trail, so the header is never empty.
 */
export function AppBreadcrumbs() {
  const { pathname } = useLocation();
  const registered = useBreadcrumbTrail();
  const crumbs: Crumb[] = registered ?? fallbackCrumb(pathname);

  return (
    <nav className="top-bar__trail" aria-label="Breadcrumb">
      {crumbs.map((crumb, index) => {
        const last = index === crumbs.length - 1;

        return (
          <Fragment key={`${crumb.label}-${index}`}>
            {index > 0 && (
              <span className="top-bar__trail-sep" aria-hidden="true">
                /
              </span>
            )}
            {crumb.to && !last ? (
              <Link className="top-bar__trail-link" to={crumb.to}>
                {crumb.label}
              </Link>
            ) : (
              <span
                className="top-bar__trail-current"
                aria-current={last ? "page" : undefined}
                title={crumb.label}
              >
                {crumb.label}
              </span>
            )}
          </Fragment>
        );
      })}
    </nav>
  );
}
