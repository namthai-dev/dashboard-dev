import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../stores/auth";
import { LoadingState } from "./LoadingState";

export function RequireAuth() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <LoadingState label="Restoring your session…" />;
  }

  if (status === "anonymous") {
    return (
      <Navigate
        to="/signin"
        replace
        state={{ from: location.pathname + location.search }}
      />
    );
  }

  return <Outlet />;
}
