import { useState } from "react";

import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { createStaRun, prepareStaRun } from "../../services/sta";
import type { HandoffDetail } from "../../types";

interface StartStaDialogProps {
  handoff: HandoffDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: (runId: string) => void;
}

/** Starts a timing run from an accepted DFT handoff. */
export function StartStaDialog({
  handoff,
  open,
  onOpenChange,
  onStarted,
}: StartStaDialogProps) {
  const [corner, setCorner] = useState("tt_025C_1v80");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit() {
    const projectId = handoff.project_id;
    if (!projectId || !corner.trim()) {
      setError("A corner is required.");
      return;
    }

    setError(null);
    setPending(true);
    try {
      const run = await createStaRun({
        project_id: projectId,
        handoff_id: handoff.id,
        deliverable_id: handoff.deliverable_id,
        corner: corner.trim(),
      });
      try {
        await prepareStaRun(run.id, handoff.deliverable);
      } catch {
        // The run page shows the failure and its message.
      }
      onOpenChange(false);
      onStarted(run.id);
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : "Something went wrong",
      );
    } finally {
      setPending(false);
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
      title="Start STA"
      description="Runs OpenSTA on the accepted DFT deliverable."
      submitLabel="Start STA"
      pendingLabel="Starting…"
      pending={pending}
      error={error}
      submitDisabled={!corner.trim()}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="sta-corner">Corner</Label>
        <Input
          id="sta-corner"
          data-autofocus
          value={corner}
          onChange={(event) => setCorner(event.target.value)}
          placeholder="tt_025C_1v80"
          maxLength={64}
          required
        />
      </div>
    </CreateDialog>
  );
}
