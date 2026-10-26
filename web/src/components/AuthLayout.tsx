import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { Logo } from "./Logo";

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth">
      <aside className="auth__aside">
        <Logo />
        <div className="auth__pitch">
          <h2>One flow of record, from RTL to tapeout.</h2>
          <p>
            Track every stage, run, and handoff with the traceability your next
            tapeout depends on.
          </p>
        </div>
        <p className="auth__note">© {new Date().getFullYear()} ASIC Flow</p>
      </aside>
      <main className="auth__main">
        <Link className="auth__back" to="/">
          ← Back to home
        </Link>
        {children}
      </main>
    </div>
  );
}
