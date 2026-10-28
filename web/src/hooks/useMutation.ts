import { useCallback, useRef, useState } from "react";

export type MutationResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: string };

export interface Mutation<T> {
  run: (...args: never[]) => Promise<MutationResult<T>>;
  pending: boolean;
  reset: () => void;
}

/**
 * Runs one async action and reports its outcome instead of throwing.
 *
 * Every form in the app surfaced errors the same way by hand; this keeps the
 * message normalisation in one place and drops results from a superseded call.
 */
export function useMutation<Args extends unknown[], T>(
  action: (...args: Args) => Promise<T>,
) {
  const [pending, setPending] = useState(false);
  const generationRef = useRef(0);
  const actionRef = useRef(action);
  actionRef.current = action;

  const run = useCallback(async (...args: Args) => {
    const generation = ++generationRef.current;
    setPending(true);

    try {
      const value = await actionRef.current(...args);
      if (generation !== generationRef.current) {
        return { ok: false as const, error: "Superseded" };
      }

      return { ok: true as const, value };
    } catch (cause) {
      return {
        ok: false as const,
        error:
          cause instanceof Error ? cause.message : "Something went wrong",
      };
    } finally {
      if (generation === generationRef.current) {
        setPending(false);
      }
    }
  }, []);

  const reset = useCallback(() => {
    generationRef.current += 1;
    setPending(false);
  }, []);

  return { run, pending, reset };
}
