import { Link } from "react-router-dom";

export function Logo() {
  return (
    <Link className="logo" to="/" aria-label="ASIC Flow home">
      <span className="logo__mark" aria-hidden="true">
        <svg viewBox="0 0 24 24">
          <path d="M7 12h10M12 7v10" />
        </svg>
      </span>
      <span className="logo__text">ASIC Flow</span>
    </Link>
  );
}
