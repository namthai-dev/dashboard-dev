import { Navigate, Outlet } from "react-router-dom";

import { useAuth } from "../stores/auth";
import { LoadingState } from "./LoadingState";

export function GuestOnly() {
  const { status } = useAuth();

  if (status === "loading") {
    return <LoadingState label="Restoring your session…" />;
  }

  if (status === "authenticated") {
    return <Navigate to="/projects" replace />;
  }

  return <Outlet />;
}
