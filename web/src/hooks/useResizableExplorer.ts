import { useCallback, useEffect, useRef, useState } from "react";

const MIN = 180;
const MAX = 480;

/**
 * Drag-to-resize for the explorer, persisted per workspace.
 *
 * Returns the width and a pointer handler for the divider.
 */
export function useResizableExplorer(storageKey: string) {
  const [width, setWidth] = useState(() => {
    const stored = Number(localStorage.getItem(storageKey));

    return stored >= MIN && stored <= MAX ? stored : 264;
  });
  const draggingRef = useRef(false);

  useEffect(() => {
    localStorage.setItem(storageKey, String(width));
  }, [storageKey, width]);

  const onPointerDown = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      draggingRef.current = true;
      event.currentTarget.setPointerCapture(event.pointerId);
    },
    [],
  );

  const onPointerMove = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (draggingRef.current) {
        setWidth(Math.min(MAX, Math.max(MIN, event.clientX - 44)));
      }
    },
    [],
  );

  const onPointerUp = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      draggingRef.current = false;
      event.currentTarget.releasePointerCapture(event.pointerId);
    },
    [],
  );

  const onKeyDown = useCallback((event: React.KeyboardEvent) => {
    if (event.key === "ArrowLeft") {
      setWidth((current) => Math.max(MIN, current - 16));
    } else if (event.key === "ArrowRight") {
      setWidth((current) => Math.min(MAX, current + 16));
    }
  }, []);

  return { width, onPointerDown, onPointerMove, onPointerUp, onKeyDown };
}
