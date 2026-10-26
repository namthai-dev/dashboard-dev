import { useEffect, useState } from "react";

import { fetchGreeting } from "../services/api";

interface GreetingState {
  greeting: string | null;
  error: string | null;
  loading: boolean;
}

export function useGreeting(): GreetingState {
  const [greeting, setGreeting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    fetchGreeting()
      .then((data) => {
        if (active) {
          setGreeting(data.message);
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setError(cause instanceof Error ? cause.message : "Unknown error");
        }
      });

    return () => {
      active = false;
    };
  }, []);

  return { greeting, error, loading: greeting === null && error === null };
}
