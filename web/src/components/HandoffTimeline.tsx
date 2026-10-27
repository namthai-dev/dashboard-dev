import { formatDateTime } from "../lib/format";
import type { HandoffEvent, HandoffEventType, User } from "../types";

const EVENT_LABELS: Record<HandoffEventType, string> = {
  CREATED: "Created",
  SUBMITTED: "Submitted",
  ACCEPTED: "Accepted",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled",
};

interface HandoffTimelineProps {
  events: HandoffEvent[];
  users: Map<string, User>;
}

export function HandoffTimeline({ events, users }: HandoffTimelineProps) {
  const ordered = [...events].sort((left, right) => left.sequence - right.sequence);

  return (
    <ol className="timeline">
      {ordered.map((event) => (
        <li className="timeline__item" key={event.id}>
          <span className="timeline__marker" aria-hidden="true" />
          <div className="timeline__body">
            <p className="timeline__heading">
              <span className="timeline__type">
                {EVENT_LABELS[event.event_type]}
              </span>
              <span className="timeline__actor">
                {users.get(event.actor_user_id)?.email ?? "Unknown user"}
              </span>
            </p>
            {event.comment && (
              <p className="timeline__comment">{event.comment}</p>
            )}
            <time className="timeline__time" dateTime={event.created_at}>
              {formatDateTime(event.created_at)}
            </time>
          </div>
        </li>
      ))}
    </ol>
  );
}
