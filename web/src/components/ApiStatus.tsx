import { useGreeting } from "../hooks/useGreeting";

export function ApiStatus() {
  const { greeting, error, loading } = useGreeting();
  const state = loading ? "connecting" : error ? "offline" : "online";
  const label = loading
    ? "Connecting to API"
    : error
      ? "API offline"
      : "API online";

  return (
    <span className={`status status--${state}`} title={greeting ?? label}>
      <span className="status__dot" aria-hidden="true" />
      {label}
    </span>
  );
}
