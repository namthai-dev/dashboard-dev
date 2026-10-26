interface HelloCardProps {
  greeting: string | null;
  error: string | null;
  loading: boolean;
}

export function HelloCard({ greeting, error, loading }: HelloCardProps) {
  return (
    <section className="card">
      {loading && <p className="muted">Loading…</p>}
      {error && <p className="error">API error: {error}</p>}
      {greeting && <p className="greeting">{greeting}</p>}
    </section>
  );
}
