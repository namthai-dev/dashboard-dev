import type { AuthResponse, User } from "../types";
import { request } from "./http";

export function registerUser(
  email: string,
  password: string,
): Promise<AuthResponse> {
  return request<AuthResponse>("/auth/register", {
    method: "POST",
    json: { email, password },
    auth: "none",
  });
}

export function loginUser(
  email: string,
  password: string,
): Promise<AuthResponse> {
  return request<AuthResponse>("/auth/login", {
    method: "POST",
    json: { email, password },
    auth: "none",
  });
}

export function fetchCurrentUser(): Promise<User> {
  return request<User>("/auth/me");
}
