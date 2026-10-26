import { Link } from "react-router-dom";

export function Hero() {
  return (
    <section className="hero">
      <div className="container hero__inner">
        <p className="eyebrow">Full-flow ASIC management</p>
        <h1 className="hero__title">
          From RTL to tapeout,
          <br />
          <span className="text-gradient">one flow of record.</span>
        </h1>
        <p className="hero__lede">
          Plan, run, and hand off every design stage in one place — with the
          traceability your next tapeout depends on.
        </p>
        <div className="hero__actions">
          <Link className="button button--primary" to="/signup">
            Get started
          </Link>
          <a className="button button--ghost" href="#features">
            See what's inside
          </a>
        </div>
        <dl className="hero__stats">
          <div>
            <dt>7</dt>
            <dd>connected stages</dd>
          </div>
          <div>
            <dt>1</dt>
            <dd>source of truth</dd>
          </div>
          <div>
            <dt>100%</dt>
            <dd>traceable results</dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
