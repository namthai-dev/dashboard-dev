import { useCallback, useEffect, useState } from "react";

import { onHandoffsChanged } from "../lib/handoffEvents";
import { listHandoffs } from "../services/handoffs";
import { getRevisions } from "../services/rtl";
import { getUsers } from "../services/users";
import type { Handoff, RevisionSummary, User } from "../types";

const POLL_MS = 60_000;
const PREVIEW_LIMIT = 5;

export interface InboxItem {
  handoff: Handoff;
  revision: RevisionSummary | null;
  sender: User | null;
}

export interface HandoffInbox {
  items: InboxItem[];
  pendingCount: number;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

function unique(values: string[]): string[] {
  return [...new Set(values)];
}

/**
 * Polls the caller's handoff inbox for the notification bell.
 *
 * The inbox endpoint already filters to handoffs received by the current user,
 * so the only client-side decision is which of them still need action.
 */
export function useHandoffInbox(): HandoffInbox {
  const [handoffs, setHandoffs] = useState<Handoff[] | null>(null);
  const [revisions, setRevisions] = useState<Map<string, RevisionSummary>>(
    new Map(),
  );
  const [users, setUsers] = useState<Map<string, User>>(new Map());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  const reload = useCallback(() => setReloadToken((value) => value + 1), []);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const inbox = await listHandoffs({ box: "inbox" });
        if (!active) {
          return;
        }

        const recent = inbox.slice(0, PREVIEW_LIMIT);
        const revisionIds = unique(
          recent
            .map((item) => item.revision_id)
            .filter((id): id is string => id !== null),
        );
        const [revisionResult, userResult] = await Promise.allSettled([
          getRevisions(revisionIds),
          getUsers(unique(recent.map((item) => item.submitter_user_id))),
        ]);
        if (!active) {
          return;
        }

        setHandoffs(inbox);
        setRevisions(
          new Map(
            revisionResult.status === "fulfilled"
              ? revisionResult.value.map((revision) => [revision.id, revision])
              : [],
          ),
        );
        setUsers(
          new Map(
            userResult.status === "fulfilled"
              ? userResult.value.map((user) => [user.id, user])
              : [],
          ),
        );
        setError(null);
      } catch (cause) {
        if (active) {
          setError(
            cause instanceof Error ? cause.message : "Something went wrong",
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [reloadToken]);

  useEffect(() => {
    const tick = () => {
      if (!document.hidden) {
        reload();
      }
    };
    const interval = window.setInterval(tick, POLL_MS);
    const onVisible = () => {
      if (!document.hidden) {
        reload();
      }
    };

    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", tick);
    const unsubscribe = onHandoffsChanged(reload);

    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", tick);
      unsubscribe();
    };
  }, [reload]);

  const items: InboxItem[] = (handoffs ?? []).slice(0, PREVIEW_LIMIT).map(
    (handoff) => ({
      handoff,
      revision: handoff.revision_id
        ? (revisions.get(handoff.revision_id) ?? null)
        : null,
      sender: users.get(handoff.submitter_user_id) ?? null,
    }),
  );

  return {
    items,
    pendingCount: (handoffs ?? []).filter(
      (handoff) => handoff.status === "SUBMITTED",
    ).length,
    loading: loading && handoffs === null,
    error,
    reload,
  };
}
