import { Navigate } from "react-router-dom";

import { AuthForm, type AuthMode } from "../components/AuthForm";
import { AuthLayout } from "../components/AuthLayout";
import { useAuth } from "../stores/auth";

export function AuthPage({ mode }: { mode: AuthMode }) {
  const { status } = useAuth();

  if (status === "authenticated") {
    return <Navigate to="/projects" replace />;
  }

  return (
    <AuthLayout>
      <AuthForm mode={mode} />
    </AuthLayout>
  );
}
