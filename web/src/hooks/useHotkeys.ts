import { useCallback, useEffect } from "react";

type HotkeyMap = Record<string, () => void>;

function isDialogOpen(): boolean {
  return document.querySelector("dialog[open], [role='dialog'], [role='alertdialog']") !== null;
}

/**
 * Binds single-key shortcuts on the window.
 *
 * Listens in the capture phase so it runs before the editor consumes keys, and
 * stays inert while a modal is open.
 */
export function useHotkeys(map: HotkeyMap) {
  const handler = useCallback(
    (event: KeyboardEvent) => {
      if (isDialogOpen()) {
        return;
      }

      const mod = event.metaKey || event.ctrlKey;
      const parts: string[] = [];
      if (mod) parts.push("mod");
      if (event.altKey) parts.push("alt");
      parts.push(event.key.toLowerCase());

      const action = map[parts.join("+")];
      if (!action) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();
      action();
    },
    [map],
  );

  useEffect(() => {
    window.addEventListener("keydown", handler, true);

    return () => window.removeEventListener("keydown", handler, true);
  }, [handler]);
}
