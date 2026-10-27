import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";

export interface ApiQueryResult<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  reload: () => void;
  setData: Dispatch<SetStateAction<T | null>>;
}

export function useApiQuery<T>(
  fetcher: () => Promise<T>,
  deps: unknown[],
): ApiQueryResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadToken, setReloadToken] = useState(0);

  const generationRef = useRef(0);
  const mountedRef = useRef(true);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const generation = ++generationRef.current;
    setLoading(true);
    setError(null);

    fetcherRef.current()
      .then((result) => {
        if (!mountedRef.current || generation !== generationRef.current) {
          return;
        }
        setData(result);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (!mountedRef.current || generation !== generationRef.current) {
          return;
        }
        setError(cause instanceof Error ? cause : new Error("Request failed"));
        setLoading(false);
      });

    // The fetcher is read through a ref so callers can pass an inline function.
  }, [...deps, reloadToken]);

  const reload = useCallback(() => {
    generationRef.current += 1;
    setReloadToken((current) => current + 1);
  }, []);

  return { data, error, loading, reload, setData };
}
