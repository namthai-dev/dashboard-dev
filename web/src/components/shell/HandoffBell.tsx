import { Bell } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { useHandoffInbox } from "../../hooks/useHandoffInbox";
import { formatRelativeTime } from "../../lib/format";
import { StatusBadge } from "../StatusBadge";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";
import { ScrollArea } from "../ui/scroll-area";
import { Skeleton } from "../ui/skeleton";

/**
 * Handoff notifications.
 *
 * The badge counts handoffs still awaiting a decision; decided ones stay in the
 * list for context but are never counted.
 */
export function HandoffBell() {
  const { items, pendingCount, loading, error, reload } = useHandoffInbox();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const label =
    pendingCount > 0
      ? `Handoffs, ${pendingCount} needing action`
      : "Handoffs";

  function openHandoff(id: string) {
    setOpen(false);
    navigate(`/handoffs/${id}`);
  }

  function viewAll() {
    setOpen(false);
    navigate(pendingCount > 0 ? "/handoffs?status=SUBMITTED" : "/handoffs");
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button className="bell" type="button" aria-label={label}>
          <Bell aria-hidden="true" size={18} strokeWidth={1.75} />
          {!error && pendingCount > 0 && (
            <span className="bell__count" aria-hidden="true">
              {pendingCount > 9 ? "9+" : pendingCount}
            </span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="bell__panel">
        <div className="bell__header">
          <span className="bell__title">Handoffs</span>
          <button className="bell__link" type="button" onClick={viewAll}>
            View all
          </button>
        </div>

        {loading && (
          <div className="bell__list" aria-hidden="true">
            <Skeleton className="bell__skeleton" />
            <Skeleton className="bell__skeleton" />
            <Skeleton className="bell__skeleton" />
          </div>
        )}

        {!loading && error && (
          <div className="bell__state">
            <p>Couldn't load handoffs.</p>
            <button className="bell__link" type="button" onClick={reload}>
              Retry
            </button>
          </div>
        )}

        {!loading && !error && items.length === 0 && (
          <p className="bell__state">
            No handoffs yet. Items sent to you appear here.
          </p>
        )}

        {!loading && !error && items.length > 0 && (
          <ScrollArea className="bell__scroll">
            <ul className="bell__list">
              {items.map(({ handoff, revision, sender }) => (
                <li key={handoff.id}>
                  <button
                    className="bell__row"
                    type="button"
                    onClick={() => openHandoff(handoff.id)}
                  >
                    <span className="bell__row-top">
                      <StatusBadge status={handoff.status} />
                      <span className="bell__row-time">
                        {formatRelativeTime(handoff.updated_at)}
                      </span>
                    </span>
                    <span className="bell__row-main">
                      {revision
                        ? `${revision.module_name} · ${revision.commit_id}`
                        : handoff.revision_id
                          ? `Revision ${handoff.revision_id.slice(0, 8)}`
                          : handoff.deliverable_kind === "DV_RESULT"
                            ? "DV results"
                            : handoff.deliverable_kind === "SYNTHESIS_RESULT"
                              ? "Synthesis results"
                              : handoff.deliverable_kind === "DFT_RESULT"
                                ? "DFT results"
                                : handoff.deliverable_kind === "STA_RESULT"
                                  ? "STA results"
                                  : handoff.deliverable_kind === "PNR_RESULT"
                                    ? "PnR results"
                                : `HDL release ${handoff.deliverable_id.slice(0, 8)}`}
                    </span>
                    <span className="bell__row-sender">
                      from {sender?.email ?? "a teammate"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </ScrollArea>
        )}
      </PopoverContent>
    </Popover>
  );
}
