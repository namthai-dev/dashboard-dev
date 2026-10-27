import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  clearAccessToken,
  getAccessToken,
  storeAccessToken,
} from "../lib/sessionToken";
import { fetchCurrentUser } from "../services/auth";
import { ApiError, setUnauthorizedHandler } from "../services/http";
import type { User } from "../types";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

export interface AuthState {
  status: AuthStatus;
  sessionExpired: boolean;
  user: User | null;
  token: string | null;
  saveSession: (token: string, user: User) => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getAccessToken());
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthStatus>(() =>
    getAccessToken() ? "loading" : "anonymous",
  );
  const [sessionExpired, setSessionExpired] = useState(false);

  useEffect(() => {
    if (!token) {
      setStatus("anonymous");
      return;
    }

    let active = true;

    fetchCurrentUser()
      .then((currentUser) => {
        if (active) {
          setUser(currentUser);
          setStatus("authenticated");
        }
      })
      .catch((cause: unknown) => {
        if (!active) {
          return;
        }
        const sessionRejected =
          cause instanceof ApiError &&
          (cause.status === 401 || cause.status === 403);
        if (sessionRejected) {
          clearAccessToken();
          setToken(null);
          setSessionExpired(true);
        }
        setUser(null);
        setStatus("anonymous");
      });

    return () => {
      active = false;
    };
  }, [token]);

  useEffect(
    () =>
      setUnauthorizedHandler(() => {
        clearAccessToken();
        setToken(null);
        setUser(null);
        setStatus("anonymous");
        setSessionExpired(true);
      }),
    [],
  );

  const value = useMemo<AuthState>(
    () => ({
      status,
      sessionExpired,
      user,
      token,
      saveSession: (nextToken, nextUser) => {
        storeAccessToken(nextToken);
        setToken(nextToken);
        setUser(nextUser);
        setStatus("authenticated");
        setSessionExpired(false);
      },
      signOut: () => {
        clearAccessToken();
        setToken(null);
        setUser(null);
        setStatus("anonymous");
        setSessionExpired(false);
      },
    }),
    [status, sessionExpired, user, token],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);

  if (context === null) {
    throw new Error("useAuth must be used within an AuthProvider");
  }

  return context;
}
