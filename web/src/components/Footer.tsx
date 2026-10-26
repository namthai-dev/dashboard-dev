import { ApiStatus } from "./ApiStatus";
import { Logo } from "./Logo";

export function Footer() {
  return (
    <footer className="footer">
      <div className="container footer__inner">
        <div className="footer__brand">
          <Logo />
          <p>Full-flow ASIC design management, from RTL to tapeout.</p>
        </div>
        <nav className="footer__links" aria-label="Footer">
          <a href="#flow">Flow</a>
          <a href="#features">Features</a>
        </nav>
        <div className="footer__meta">
          <ApiStatus />
          <p>© {new Date().getFullYear()} ASIC Flow</p>
        </div>
      </div>
    </footer>
  );
}
