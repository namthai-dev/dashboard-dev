import { useEffect, useState } from "react";

import { nextStage } from "../../lib/deliverableStages";
import { useMutation } from "../../hooks/useMutation";
import { ApiError } from "../../services/http";
import { createHandoff } from "../../services/handoffs";
import { lookupUserByEmail } from "../../services/users";
import { useAuth } from "../../stores/auth";
import type { DeliverableEnvelope, DeliverableKind, User } from "../../types";
import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

type LookupState = "idle" | "loading" | "found" | "missing" | "error";

interface NewHandoffDialogProps {
  deliverableKind: DeliverableKind;
  deliverableId: string;
  projectId: string;
  deliverable: Partial<DeliverableEnvelope>;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (handoffId: string) => void;
}

/**
 * Creates a draft handoff to a receiver resolved by exact email.
 *
 * The lookup is debounced because every keystroke would otherwise hit the
 * users endpoint.
 */
export function NewHandoffDialog({
  deliverableKind,
  deliverableId,
  projectId,
  deliverable,
  open,
  onOpenChange,
  onCreated,
}: NewHandoffDialogProps) {
  const { user } = useAuth();
  const [email, setEmail] = useState("");
  const [receiver, setReceiver] = useState<User | null>(null);
  const [lookupState, setLookupState] = useState<LookupState>("idle");
  const [lookupMessage, setLookupMessage] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation((input: {
    receiver_user_id: string;
    note: string | null;
  }) =>
    createHandoff({
      deliverable_kind: deliverableKind,
      deliverable_id: deliverableId,
      project_id: projectId,
      stage: nextStage(deliverableKind),
      deliverable,
      ...input,
    }),
  );

  useEffect(() => {
    const trimmed = email.trim();

    if (!trimmed) {
      setReceiver(null);
      setLookupState("idle");
      setLookupMessage(null);
      return;
    }

    let active = true;
    setReceiver(null);
    setLookupState("loading");
    setLookupMessage(null);

    const timer = window.setTimeout(async () => {
      try {
        const found = await lookupUserByEmail(trimmed);
        if (!active) {
          return;
        }

        if (found.id === user?.id) {
          setLookupState("error");
          setLookupMessage("You cannot send a handoff to yourself.");
          return;
        }

        setReceiver(found);
        setLookupState("found");
      } catch (cause) {
        if (!active) {
          return;
        }

        setReceiver(null);
        if (cause instanceof ApiError && cause.status === 404) {
          setLookupState("missing");
          setLookupMessage("No user found with that email.");
        } else {
          setLookupState("error");
          setLookupMessage(
            cause instanceof Error ? cause.message : "Lookup failed.",
          );
        }
      }
    }, 500);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [email, user?.id]);

  async function handleSubmit() {
    if (!receiver) {
      setError("Choose a valid receiver first.");
      return;
    }

    setError(null);
    const result = await run({
      receiver_user_id: receiver.id,
      note: note.trim() || null,
    });

    if (result.ok) {
      setEmail("");
      setNote("");
      setReceiver(null);
      onOpenChange(false);
      onCreated(result.value.id);
    } else {
      setError(result.error);
    }
  }

  return (
    <CreateDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setError(null);
        }
        onOpenChange(next);
      }}
      title="Create handoff"
      description={
        deliverableKind === "HDL_REVISION"
          ? "Sends this published HDL release to another engineer for review."
          : deliverableKind === "DV_RESULT"
            ? "Sends these verification results to another engineer for review."
            : deliverableKind === "SYNTHESIS_RESULT"
              ? "Sends these synthesis results to another engineer for review."
              : deliverableKind === "DFT_RESULT"
                ? "Sends these DFT results to another engineer for review."
                : deliverableKind === "STA_RESULT"
                  ? "Sends these timing results to another engineer for review."
                  : deliverableKind === "PNR_RESULT"
                    ? "Sends these physical results to another engineer for review."
                : "Sends this sealed revision to another engineer for review."
      }
      submitLabel="Create handoff"
      pendingLabel="Creating…"
      pending={pending}
      error={error}
      submitDisabled={!receiver}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="handoff-receiver">Receiver email</Label>
        <Input
          id="handoff-receiver"
          data-autofocus
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          placeholder="teammate@company.com"
          required
        />
        {lookupState === "loading" && (
          <p className="create-dialog__hint">Looking up…</p>
        )}
        {lookupState === "found" && receiver && (
          <p className="create-dialog__hint">Sending to {receiver.email}</p>
        )}
        {lookupMessage && (
          <p className="create-dialog__hint" role="status">
            {lookupMessage}
          </p>
        )}
      </div>
      <div className="create-dialog__field">
        <Label htmlFor="handoff-note">Note</Label>
        <Textarea
          id="handoff-note"
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Optional context for the receiver"
          maxLength={2000}
          rows={3}
        />
      </div>
    </CreateDialog>
  );
}
