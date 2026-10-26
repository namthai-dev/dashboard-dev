function TraceIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="6" cy="6" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="M8.5 6h4a3 3 0 0 1 3 3v6" />
    </svg>
  );
}

function HandoffIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4 7h14l-3.5-3.5" />
      <path d="M20 17H6l3.5 3.5" />
    </svg>
  );
}

function RunIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="m10 8.5 5 3.5-5 3.5z" />
    </svg>
  );
}

function TeamIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20a6 6 0 0 1 12 0" />
      <path d="M16 5.5a3 3 0 0 1 0 5" />
      <path d="M18.5 20a6 6 0 0 0-3-5.2" />
    </svg>
  );
}

const features = [
  {
    title: "Traceable by design",
    detail:
      "Every artifact links back to its module, revision, EDA run, and logs.",
    icon: TraceIcon,
  },
  {
    title: "Validated handoffs",
    detail:
      "Dependencies and checks are enforced before work moves downstream.",
    icon: HandoffIcon,
  },
  {
    title: "Live EDA runs",
    detail:
      "Queue, monitor, and cancel long-running jobs without blocking the team.",
    icon: RunIcon,
  },
  {
    title: "Team dashboards",
    detail:
      "Each design team gets a focused view of its modules and deliverables.",
    icon: TeamIcon,
  },
];

export function Features() {
  return (
    <section className="section section--surface" id="features">
      <div className="container">
        <header className="section__header">
          <p className="eyebrow">Built for silicon teams</p>
          <h2>Everything the flow needs, nothing it doesn't.</h2>
          <p className="section__lede">
            A focused set of tools that keep every stage, run, and handoff
            accountable.
          </p>
        </header>
        <div className="feature-grid">
          {features.map(({ title, detail, icon: Icon }) => (
            <article className="feature-card" key={title}>
              <span className="feature-card__icon">
                <Icon />
              </span>
              <h3>{title}</h3>
              <p>{detail}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
