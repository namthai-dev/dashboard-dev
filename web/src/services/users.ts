import type { User } from "../types";
import { request } from "./http";

const resolvedUsers = new Map<string, User>();

export async function lookupUserByEmail(email: string): Promise<User> {
  const user = await request<User>(
    `/auth/users/lookup?email=${encodeURIComponent(email)}`,
  );
  resolvedUsers.set(user.id, user);

  return user;
}

export async function getUsers(ids: string[]): Promise<User[]> {
  if (ids.length === 0) {
    return [];
  }

  const found = new Map<string, User>();
  const missing: string[] = [];

  for (const id of ids) {
    const cached = resolvedUsers.get(id);
    if (cached) {
      found.set(id, cached);
    } else if (!missing.includes(id)) {
      missing.push(id);
    }
  }

  if (missing.length > 0) {
    const params = new URLSearchParams();
    for (const id of missing) {
      params.append("ids", id);
    }

    const users = await request<User[]>(`/auth/users?${params.toString()}`);
    for (const user of users) {
      resolvedUsers.set(user.id, user);
      found.set(user.id, user);
    }
  }

  return ids
    .map((id) => found.get(id))
    .filter((user): user is User => user !== undefined);
}
