import { Navigate } from "react-router-dom";

import { AuthForm, type AuthMode } from "../components/AuthForm";
import { AuthLayout } from "../components/AuthLayout";
import { useAuth } from "../stores/auth";

export function AuthPage({ mode }: { mode: AuthMode }) {
  const { user } = useAuth();

  if (user) {
    return <Navigate to="/" replace />;
  }

  return (
    <AuthLayout>
      <AuthForm mode={mode} />
    </AuthLayout>
  );
}
