import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";

import { Banner } from "./Banner";
import type { Waveform, WaveformSignal } from "../types";

const SVG_WIDTH = 1000;
const LABEL_WIDTH = 190;
const PLOT_LEFT = LABEL_WIDTH;
const PLOT_WIDTH = SVG_WIDTH - LABEL_WIDTH;
const AXIS_HEIGHT = 26;
const ROW_HEIGHT = 24;
const SCOPE_HEIGHT = 22;
const MIN_SPAN_DIVISOR = 1000;
const ZOOM_STEP = 1.6;
const WHEEL_ZOOM_FACTOR = 0.0015;

interface ScopeRow {
  kind: "scope";
  scope: string;
  y: number;
}

interface SignalRow {
  kind: "signal";
  signal: WaveformSignal;
  y: number;
}

type LayoutRow = ScopeRow | SignalRow;

interface TraceContext {
  viewStart: number;
  viewEnd: number;
  span: number;
}

interface ViewRange {
  start: number;
  end: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

function formatTime(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Number.isInteger(value)) {
    return String(value);
  }
  return value.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function niceStep(rawStep: number): number {
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const fraction = rawStep / magnitude;

  if (fraction <= 1) {
    return magnitude;
  }
  if (fraction <= 2) {
    return 2 * magnitude;
  }
  if (fraction <= 5) {
    return 5 * magnitude;
  }
  return 10 * magnitude;
}

function buildTicks(start: number, end: number): number[] {
  const span = end - start;
  if (span <= 0) {
    return start === 0 ? [0] : [];
  }

  const step = niceStep(span / 8);
  if (!(step > 0) || !Number.isFinite(step)) {
    return [];
  }

  const firstIndex = Math.ceil(start / step);
  const lastIndex = Math.floor(end / step);
  const ticks: number[] = [];

  for (
    let index = firstIndex;
    index <= lastIndex && ticks.length < 20;
    index += 1
  ) {
    ticks.push(index * step);
  }

  return ticks;
}

function buildLayout(signals: WaveformSignal[]): {
  rows: LayoutRow[];
  height: number;
} {
  const rows: LayoutRow[] = [];
  let y = AXIS_HEIGHT + 6;
  let currentScope: string | null = null;

  for (const signal of signals) {
    if (signal.scope !== currentScope) {
      rows.push({ kind: "scope", scope: signal.scope, y });
      y += SCOPE_HEIGHT;
      currentScope = signal.scope;
    }

    rows.push({ kind: "signal", signal, y });
    y += ROW_HEIGHT;
  }

  return { rows, height: Math.max(y + 8, AXIS_HEIGHT + 48) };
}

/** Index of the first change strictly after `time`. */
function upperBound(changes: WaveformSignal["changes"], time: number): number {
  let low = 0;
  let high = changes.length;

  while (low < high) {
    const mid = (low + high) >>> 1;
    if (changes[mid][0] <= time) {
      low = mid + 1;
    } else {
      high = mid;
    }
  }

  return low;
}

/** Last value at or before `time`, or null when the signal has no changes. */
function valueAt(signal: WaveformSignal, time: number): string | null {
  const changes = signal.changes;
  if (changes.length === 0) {
    return null;
  }

  const index = Math.max(0, upperBound(changes, time) - 1);
  return changes[index][1];
}

function vectorToHex(binary: string): string | null {
  if (!/^[01]+$/.test(binary)) {
    return null;
  }

  const padded = binary.padStart(Math.ceil(binary.length / 4) * 4, "0");
  let hex = "";

  for (let index = 0; index < padded.length; index += 4) {
    hex += Number.parseInt(padded.slice(index, index + 4), 2).toString(16);
  }

  return hex.toUpperCase();
}

function timeToX(time: number, context: TraceContext): number {
  return PLOT_LEFT + ((time - context.viewStart) / context.span) * PLOT_WIDTH;
}

function signalLevelY(value: string, rowY: number): number {
  const high = rowY + 5;
  const low = rowY + ROW_HEIGHT - 5;

  if (value === "1") {
    return high;
  }
  if (value === "0") {
    return low;
  }
  return (high + low) / 2;
}

function scalarPath(
  signal: WaveformSignal,
  rowY: number,
  context: TraceContext,
): string | null {
  const changes = signal.changes;
  if (changes.length === 0) {
    return null;
  }

  let index = upperBound(changes, context.viewStart) - 1;
  if (index < 0) {
    index = 0;
  }

  let value = changes[index][1];
  const parts = [
    `M ${timeToX(context.viewStart, context).toFixed(2)} ${signalLevelY(
      value,
      rowY,
    ).toFixed(2)}`,
  ];

  for (
    let changeIndex = index + 1;
    changeIndex < changes.length;
    changeIndex += 1
  ) {
    const [time, nextValue] = changes[changeIndex];
    if (time > context.viewEnd) {
      break;
    }

    const x = timeToX(time, context).toFixed(2);
    parts.push(`L ${x} ${signalLevelY(value, rowY).toFixed(2)}`);
    parts.push(`L ${x} ${signalLevelY(nextValue, rowY).toFixed(2)}`);
    value = nextValue;
  }

  parts.push(
    `L ${timeToX(context.viewEnd, context).toFixed(2)} ${signalLevelY(
      value,
      rowY,
    ).toFixed(2)}`,
  );

  return parts.join(" ");
}

function segmentLabel(
  value: string,
  width: number,
  pixelWidth: number,
): string | null {
  const maxChars = Math.floor((pixelWidth - 10) / 6.5);
  if (maxChars < 3) {
    return null;
  }

  const hex = width <= 64 ? vectorToHex(value) : null;
  const text = hex ? `0x${hex}` : value;

  return text.length > maxChars
    ? `${text.slice(0, Math.max(1, maxChars - 1))}…`
    : text;
}

function truncateLabel(value: string, maxLength = 28): string {
  return value.length > maxLength
    ? `${value.slice(0, maxLength - 1)}…`
    : value;
}

function renderScalarTrace(
  signal: WaveformSignal,
  rowY: number,
  context: TraceContext,
) {
  const path = scalarPath(signal, rowY, context);
  if (!path) {
    return null;
  }

  return <path className="waveform__trace" d={path} />;
}

function renderVectorTrace(
  signal: WaveformSignal,
  rowY: number,
  context: TraceContext,
) {
  const changes = signal.changes;
  if (changes.length === 0) {
    return null;
  }

  let index = upperBound(changes, context.viewStart) - 1;
  if (index < 0) {
    index = 0;
  }

  const midY = rowY + ROW_HEIGHT / 2;
  const segments: string[] = [];
  const markers: string[] = [];
  const labels: ReactNode[] = [];
  let lastMarkerX = Number.NEGATIVE_INFINITY;

  for (
    let changeIndex = index;
    changeIndex < changes.length;
    changeIndex += 1
  ) {
    const [time, value] = changes[changeIndex];
    if (time > context.viewEnd) {
      break;
    }

    const segmentStart = Math.max(time, context.viewStart);
    const nextTime =
      changeIndex + 1 < changes.length
        ? changes[changeIndex + 1][0]
        : context.viewEnd;
    const segmentEnd = Math.min(nextTime, context.viewEnd);
    const x1 = timeToX(segmentStart, context);
    const x2 = timeToX(segmentEnd, context);

    if (x2 > x1) {
      segments.push(
        `M ${x1.toFixed(2)} ${midY.toFixed(2)} L ${x2.toFixed(2)} ${midY.toFixed(
          2,
        )}`,
      );

      const label = segmentLabel(value, signal.width, x2 - x1);
      if (label) {
        labels.push(
          <text
            key={`label-${changeIndex}`}
            className="waveform__value"
            x={((x1 + x2) / 2).toFixed(2)}
            y={midY.toFixed(2)}
            textAnchor="middle"
            dominantBaseline="middle"
          >
            {label}
          </text>,
        );
      }
    }

    if (time > context.viewStart) {
      const x = timeToX(time, context);
      // Sub-pixel transitions would only add noise and DOM weight.
      if (x - lastMarkerX >= 0.75 && x >= PLOT_LEFT && x <= SVG_WIDTH) {
        markers.push(
          `M ${(x - 3).toFixed(2)} ${midY.toFixed(2)} L ${x.toFixed(2)} ${(
            midY - 3
          ).toFixed(2)} L ${(x + 3).toFixed(2)} ${midY.toFixed(
            2,
          )} L ${x.toFixed(2)} ${(midY + 3).toFixed(2)} Z`,
        );
        lastMarkerX = x;
      }
    }
  }

  return (
    <g>
      <path className="waveform__vector-segment" d={segments.join(" ")} />
      <path className="waveform__transition" d={markers.join(" ")} />
      {labels}
    </g>
  );
}

export function WaveformViewer({
  waveform,
  onDownloadVcd,
}: {
  waveform: Waveform;
  onDownloadVcd?: () => void;
}) {
  const totalEnd = waveform.end_time > 0 ? waveform.end_time : 0;
  const minSpan = totalEnd > 0 ? totalEnd / MIN_SPAN_DIVISOR : 0;
  const layout = useMemo(
    () => buildLayout(waveform.signals),
    [waveform.signals],
  );

  const [view, setView] = useState<ViewRange>({ start: 0, end: totalEnd });
  const [cursorTime, setCursorTime] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    viewStart: number;
    viewEnd: number;
  } | null>(null);

  useEffect(() => {
    setView({ start: 0, end: totalEnd });
    setCursorTime(null);
  }, [waveform, totalEnd]);

  const viewStart = Math.min(Math.max(view.start, 0), totalEnd);
  const viewEnd = Math.min(Math.max(view.end, viewStart), totalEnd);
  const span = viewEnd - viewStart;
  const hasSpan = span > 0;

  const applyZoom = useCallback(
    (factor: number, anchor: number) => {
      if (totalEnd <= 0) {
        return;
      }

      setView((current) => {
        const currentSpan = current.end - current.start;
        if (!(currentSpan > 0)) {
          return { start: 0, end: totalEnd };
        }

        const nextSpan = clamp(currentSpan * factor, minSpan, totalEnd);
        let start =
          anchor - ((anchor - current.start) / currentSpan) * nextSpan;
        start = clamp(start, 0, Math.max(0, totalEnd - nextSpan));

        return { start, end: start + nextSpan };
      });
    },
    [minSpan, totalEnd],
  );

  function resetView() {
    setView({ start: 0, end: totalEnd });
  }

  const pointerPosition = useCallback((clientX: number, clientY: number) => {
    const svg = svgRef.current;
    if (!svg) {
      return null;
    }

    const screenMatrix = svg.getScreenCTM();
    if (!screenMatrix) {
      return null;
    }

    return new DOMPoint(clientX, clientY).matrixTransform(
      screenMatrix.inverse(),
    );
  }, []);

  function xToTime(x: number): number {
    if (!hasSpan) {
      return viewStart;
    }
    return viewStart + ((x - PLOT_LEFT) / PLOT_WIDTH) * span;
  }

  function timeFromClientX(clientX: number): number | null {
    const point = pointerPosition(clientX, 0);
    if (!point) {
      return null;
    }
    return clamp(xToTime(point.x), viewStart, viewEnd);
  }

  useEffect(() => {
    const panel = scrollRef.current;
    if (!panel || totalEnd <= 0) {
      return;
    }

    function handleWheel(event: WheelEvent) {
      event.preventDefault();

      const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
      const anchor =
        timeFromClientX(event.clientX) ?? (view.start + view.end) / 2;

      applyZoom(Math.exp(delta * WHEEL_ZOOM_FACTOR), anchor);
    }

    panel.addEventListener("wheel", handleWheel, { passive: false });
    return () => panel.removeEventListener("wheel", handleWheel);
  }, [applyZoom, totalEnd, view.start, view.end, viewStart, viewEnd, span]);

  function handlePointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    if (!hasSpan || totalEnd <= 0 || event.button !== 0) {
      return;
    }

    const point = pointerPosition(event.clientX, event.clientY);
    if (!point || point.x < PLOT_LEFT || point.x > SVG_WIDTH) {
      return;
    }

    dragRef.current = {
      pointerId: event.pointerId,
      startX: point.x,
      viewStart,
      viewEnd,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
  }

  function handlePointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const drag = dragRef.current;
    if (drag && drag.pointerId === event.pointerId) {
      const point = pointerPosition(event.clientX, event.clientY);
      if (!point) {
        return;
      }

      const dragSpan = drag.viewEnd - drag.viewStart;
      const deltaTime = -((point.x - drag.startX) / PLOT_WIDTH) * dragSpan;
      const nextStart = clamp(
        drag.viewStart + deltaTime,
        0,
        Math.max(0, totalEnd - dragSpan),
      );

      setView({ start: nextStart, end: nextStart + dragSpan });
      return;
    }

    if (!hasSpan || totalEnd <= 0) {
      return;
    }

    const point = pointerPosition(event.clientX, event.clientY);
    if (!point || point.x < PLOT_LEFT || point.x > SVG_WIDTH) {
      return;
    }

    setCursorTime(clamp(xToTime(point.x), 0, totalEnd));
  }

  function handlePointerUp(event: ReactPointerEvent<SVGSVGElement>) {
    if (dragRef.current?.pointerId !== event.pointerId) {
      return;
    }

    dragRef.current = null;
    setDragging(false);

    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  }

  const ticks = useMemo(
    () => buildTicks(viewStart, viewEnd),
    [viewStart, viewEnd],
  );

  const rowElements = useMemo(() => {
    const context: TraceContext = { viewStart, viewEnd, span };

    return layout.rows.map((row) => {
      if (row.kind === "scope") {
        return (
          <g key={`scope-${row.scope}-${row.y}`}>
            <rect
              className="waveform__scope-bg"
              x={0}
              y={row.y}
              width={SVG_WIDTH}
              height={SCOPE_HEIGHT}
            />
            <text
              className="waveform__scope"
              x={12}
              y={row.y + SCOPE_HEIGHT - 6}
            >
              {row.scope || "(top)"}
            </text>
          </g>
        );
      }

      const midY = row.y + ROW_HEIGHT / 2;

      return (
        <g key={`signal-${row.signal.id}-${row.y}`}>
          <title>{row.signal.name}</title>
          <text
            className="waveform__signal-name"
            x={12}
            y={midY}
            dominantBaseline="middle"
          >
            {truncateLabel(row.signal.name)}
          </text>
          {hasSpan &&
            (row.signal.width === 1
              ? renderScalarTrace(row.signal, row.y, context)
              : renderVectorTrace(row.signal, row.y, context))}
        </g>
      );
    });
  }, [hasSpan, layout, span, viewEnd, viewStart]);

  const effectiveCursorTime =
    cursorTime !== null && hasSpan
      ? clamp(cursorTime, viewStart, viewEnd)
      : null;

  const cursorValues = useMemo(() => {
    if (effectiveCursorTime === null) {
      return [];
    }

    return waveform.signals.map((signal) => ({
      signal,
      value: valueAt(signal, effectiveCursorTime),
    }));
  }, [effectiveCursorTime, waveform.signals]);

  const cursorX =
    effectiveCursorTime !== null
      ? PLOT_LEFT + ((effectiveCursorTime - viewStart) / span) * PLOT_WIDTH
      : null;

  const timescale = waveform.timescale ? ` ${waveform.timescale}` : "";
  const atMinSpan = !hasSpan || span <= minSpan * 1.0001;
  const atFullRange = !hasSpan || span >= totalEnd * 0.9999;

  return (
    <div className="waveform-viewer">
      <div className="waveform__toolbar">
        <div className="waveform__meta">
          <span className="waveform__timescale">
            Timescale: {waveform.timescale || "—"}
          </span>
          {effectiveCursorTime !== null && (
            <span className="waveform__cursor-label">
              Cursor: {formatTime(effectiveCursorTime)}
              {timescale}
            </span>
          )}
        </div>
        <div className="waveform__zoom" role="group" aria-label="Waveform zoom">
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={() => applyZoom(1 / ZOOM_STEP, (viewStart + viewEnd) / 2)}
            disabled={!hasSpan || totalEnd <= 0 || atMinSpan}
            aria-label="Zoom in"
          >
            Zoom in
          </button>
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={() => applyZoom(ZOOM_STEP, (viewStart + viewEnd) / 2)}
            disabled={!hasSpan || totalEnd <= 0 || atFullRange}
            aria-label="Zoom out"
          >
            Zoom out
          </button>
          <button
            className="button button--ghost button--small"
            type="button"
            onClick={resetView}
            disabled={!hasSpan || (viewStart === 0 && viewEnd === totalEnd)}
            aria-label="Reset zoom"
          >
            Reset
          </button>
        </div>
      </div>

      <div
        className="waveform__scroll"
        ref={scrollRef}
        tabIndex={0}
        role="region"
        aria-label="Waveform plot, scrollable"
      >
        <svg
          ref={svgRef}
          className={`waveform__svg${
            dragging ? " waveform__svg--dragging" : ""
          }`}
          viewBox={`0 0 ${SVG_WIDTH} ${layout.height}`}
          role="img"
          aria-label={`Waveform with ${waveform.signals.length} signals from 0 to ${formatTime(
            totalEnd,
          )}${timescale}`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
        >
          <rect
            className="waveform__label-bg"
            x={0}
            y={0}
            width={LABEL_WIDTH}
            height={layout.height}
          />
          <rect
            className="waveform__plot-bg"
            x={PLOT_LEFT}
            y={AXIS_HEIGHT}
            width={PLOT_WIDTH}
            height={Math.max(0, layout.height - AXIS_HEIGHT)}
          />

          {ticks.map((tick) => {
            const x =
              PLOT_LEFT + ((tick - viewStart) / (span || 1)) * PLOT_WIDTH;
            return (
              <g key={`tick-${tick}`}>
                <line
                  className="waveform__grid-line"
                  x1={x}
                  y1={AXIS_HEIGHT}
                  x2={x}
                  y2={layout.height}
                />
                <text
                  className="waveform__axis-label"
                  x={x}
                  y={AXIS_HEIGHT - 9}
                  textAnchor="middle"
                >
                  {formatTime(tick)}
                </text>
              </g>
            );
          })}

          <line
            className="waveform__axis-line"
            x1={PLOT_LEFT}
            y1={AXIS_HEIGHT}
            x2={SVG_WIDTH}
            y2={AXIS_HEIGHT}
          />
          <line
            className="waveform__axis-line"
            x1={PLOT_LEFT}
            y1={AXIS_HEIGHT}
            x2={PLOT_LEFT}
            y2={layout.height}
          />
          <text className="waveform__axis-label" x={12} y={AXIS_HEIGHT - 9}>
            Signal
          </text>

          {rowElements}

          {waveform.signals.length === 0 && (
            <text
              className="waveform__empty-note"
              x={PLOT_LEFT + 12}
              y={AXIS_HEIGHT + 26}
            >
              No signals in this waveform.
            </text>
          )}

          {cursorX !== null && (
            <line
              className="waveform__cursor-line"
              x1={cursorX}
              y1={AXIS_HEIGHT}
              x2={cursorX}
              y2={layout.height}
            />
          )}
        </svg>
      </div>

      {effectiveCursorTime !== null && (
        <div className="waveform__readout">
          <div className="waveform__readout-header">
            <span className="waveform__readout-time">
              Cursor: {formatTime(effectiveCursorTime)}
              {timescale}
            </span>
            <span className="waveform__readout-hint">
              Values at the cursor position
            </span>
          </div>
          <div className="waveform__readout-list">
            {cursorValues.map(({ signal, value }) => {
              const hex =
                signal.width > 1 && signal.width <= 64 && value
                  ? vectorToHex(value)
                  : null;

              return (
                <div className="waveform__readout-row" key={signal.id}>
                  <span className="waveform__readout-name">
                    {signal.scope ? `${signal.scope}.` : ""}
                    {signal.name}
                  </span>
                  <span className="waveform__readout-value">
                    {value ?? "—"}
                    {hex && (
                      <span className="waveform__readout-hex">{`0x${hex}`}</span>
                    )}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {waveform.truncated && (
        <div className="waveform__truncation">
          <Banner tone="warning">
            <span>
              This waveform was truncated and may not cover the full simulation.
            </span>
            {onDownloadVcd && (
              <button
                className="button button--ghost button--small"
                type="button"
                onClick={onDownloadVcd}
              >
                Download VCD
              </button>
            )}
          </Banner>
        </div>
      )}
    </div>
  );
}
