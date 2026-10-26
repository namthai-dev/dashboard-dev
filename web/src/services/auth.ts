import type { AuthResponse, User } from "../types";

async function submitCredentials(
  path: string,
  email: string,
  password: string,
): Promise<AuthResponse> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      detail?: string;
    } | null;
    throw new Error(body?.detail ?? `Request failed with status ${response.status}`);
  }

  return response.json() as Promise<AuthResponse>;
}

export function registerUser(
  email: string,
  password: string,
): Promise<AuthResponse> {
  return submitCredentials("/api/v1/auth/register", email, password);
}

export function loginUser(
  email: string,
  password: string,
): Promise<AuthResponse> {
  return submitCredentials("/api/v1/auth/login", email, password);
}

export async function fetchCurrentUser(token: string): Promise<User> {
  const response = await fetch("/api/v1/auth/me", {
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!response.ok) {
    throw new Error("Session expired");
  }

  return response.json() as Promise<User>;
}
