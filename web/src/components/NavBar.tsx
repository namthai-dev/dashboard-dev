import { Logo } from "./Logo";

export function NavBar() {
  return (
    <header className="nav">
      <div className="container nav__inner">
        <Logo />
        <nav className="nav__links" aria-label="Primary">
          <a href="#flow">Flow</a>
          <a href="#features">Features</a>
          <a className="button button--primary button--small" href="#flow">
            Get started
          </a>
        </nav>
      </div>
    </header>
  );
}
