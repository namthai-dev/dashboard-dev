import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { loginUser, registerUser } from "../services/auth";
import { useAuth } from "../stores/auth";

export type AuthMode = "signin" | "signup";

export function AuthForm({ mode }: { mode: AuthMode }) {
  const isSignUp = mode === "signup";
  const navigate = useNavigate();
  const location = useLocation();
  const { saveSession } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);

    try {
      const result = isSignUp
        ? await registerUser(email, password)
        : await loginUser(email, password);
      saveSession(result.access_token, result.user);
      const redirectTo =
        (location.state as { from?: string } | null)?.from ?? "/projects";
      navigate(redirectTo);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-card">
      <p className="eyebrow">{isSignUp ? "Create your account" : "Welcome back"}</p>
      <h1>{isSignUp ? "Start your flow" : "Sign in to ASIC Flow"}</h1>
      <p className="auth-card__lede">
        {isSignUp
          ? "Set up your team's source of truth in a minute."
          : "Pick up where your design left off."}
      </p>

      <form className="auth-form" onSubmit={handleSubmit}>
        <label className="field">
          <span>Email</span>
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
            autoComplete="email"
            required
          />
        </label>

        <label className="field">
          <span>Password</span>
          <span className="field__control">
            <input
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={
                isSignUp ? "At least 8 characters" : "Your password"
              }
              autoComplete={isSignUp ? "new-password" : "current-password"}
              minLength={8}
              required
            />
            <button
              className="field__toggle"
              type="button"
              onClick={() => setShowPassword((visible) => !visible)}
            >
              {showPassword ? "Hide" : "Show"}
            </button>
          </span>
        </label>

        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}

        <button
          className="button button--primary button--block"
          type="submit"
          disabled={submitting}
        >
          {submitting
            ? "Please wait…"
            : isSignUp
              ? "Create account"
              : "Sign in"}
        </button>
      </form>

      <p className="auth-card__switch">
        {isSignUp ? "Already have an account? " : "New to ASIC Flow? "}
        <Link to={isSignUp ? "/signin" : "/signup"}>
          {isSignUp ? "Sign in" : "Create one"}
        </Link>
      </p>
    </div>
  );
}
