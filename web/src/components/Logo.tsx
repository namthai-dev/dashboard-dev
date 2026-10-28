import { Link } from "react-router-dom";

interface LogoProps {
  /** Where the mark links. The dashboard shell points it at /projects. */
  to?: string;
}

export function Logo({ to = "/" }: LogoProps) {
  return (
    <Link className="logo" to={to} aria-label="ASIC Flow">
      <span className="logo__mark" aria-hidden="true">
        <svg viewBox="0 0 24 24">
          <path d="M7 12h10M12 7v10" />
        </svg>
      </span>
      <span className="logo__text">ASIC Flow</span>
    </Link>
  );
}
