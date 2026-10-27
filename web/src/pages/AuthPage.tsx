import { Navigate, useLocation } from "react-router-dom";

import { AuthForm, type AuthMode } from "../components/AuthForm";
import { AuthLayout } from "../components/AuthLayout";
import { Banner } from "../components/Banner";
import { useAuth } from "../stores/auth";

export function AuthPage({ mode }: { mode: AuthMode }) {
  const { status } = useAuth();
  const location = useLocation();
  const reason = (location.state as { reason?: string } | null)?.reason;

  if (status === "authenticated") {
    return <Navigate to="/projects" replace />;
  }

  return (
    <AuthLayout>
      <div className="auth__content">
        {reason === "expired" && (
          <Banner tone="info">Your session expired. Sign in again.</Banner>
        )}
        <AuthForm mode={mode} />
      </div>
    </AuthLayout>
  );
}
