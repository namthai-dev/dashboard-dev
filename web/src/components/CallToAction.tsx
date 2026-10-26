import { Link } from "react-router-dom";

export function CallToAction() {
  return (
    <section className="cta">
      <div className="container">
        <div className="cta__inner">
          <h2>Ready to close your next tapeout with confidence?</h2>
          <p>Bring every stage, run, and handoff into one flow of record.</p>
          <Link className="button button--light" to="/signup">
            Get started
          </Link>
        </div>
      </div>
    </section>
  );
}
