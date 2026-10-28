import { Moon, Sun } from "lucide-react";

import { useTheme } from "../../stores/theme";

/**
 * Switches between the light and dark palettes.
 *
 * The icon shows the theme that will be applied, and the accessible name says
 * what clicking does.
 */
export function ThemeToggle() {
  const { resolvedTheme, toggleTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const Icon = dark ? Sun : Moon;

  return (
    <button
      className="theme-toggle"
      type="button"
      onClick={toggleTheme}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      title={dark ? "Switch to light theme" : "Switch to dark theme"}
    >
      <Icon aria-hidden="true" size={18} strokeWidth={1.75} />
    </button>
  );
}
