import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { fetchCurrentUser } from "../services/auth";
import type { User } from "../types";

interface AuthState {
  user: User | null;
  token: string | null;
  saveSession: (token: string, user: User) => void;
  signOut: () => void;
}

const TOKEN_KEY = "asic-flow-token";

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_KEY),
  );
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    if (!token) {
      return;
    }

    let active = true;

    fetchCurrentUser(token)
      .then((currentUser) => {
        if (active) {
          setUser(currentUser);
        }
      })
      .catch(() => {
        if (!active) {
          return;
        }
        localStorage.removeItem(TOKEN_KEY);
        setToken(null);
        setUser(null);
      });

    return () => {
      active = false;
    };
  }, [token]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      token,
      saveSession: (nextToken, nextUser) => {
        localStorage.setItem(TOKEN_KEY, nextToken);
        setToken(nextToken);
        setUser(nextUser);
      },
      signOut: () => {
        localStorage.removeItem(TOKEN_KEY);
        setToken(null);
        setUser(null);
      },
    }),
    [user, token],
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
