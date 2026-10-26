import type { Greeting } from "../types";

export async function fetchGreeting(): Promise<Greeting> {
  const response = await fetch("/api/v1/hello");

  if (!response.ok) {
    throw new Error(`API request failed with status ${response.status}`);
  }

  return response.json() as Promise<Greeting>;
}
