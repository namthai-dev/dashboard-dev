import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createRevision } from "../../services/workspaces";
import { CreateDialog } from "./CreateDialog";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

interface NewWorkspaceRevisionDialogProps {
  workspaceId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (sequence: number) => void;
}

export function NewWorkspaceRevisionDialog({
  workspaceId,
  open,
  onOpenChange,
  onCreated,
}: NewWorkspaceRevisionDialogProps) {
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation((input: { message: string | null }) =>
    createRevision(workspaceId, input),
  );

  async function handleSubmit() {
    setError(null);
    const result = await run({ message: message.trim() || null });

    if (result.ok) {
      setMessage("");
      onOpenChange(false);
      onCreated(result.value.sequence);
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
      title="Create revision"
      description="Snapshots every file in this workspace so jobs run against a fixed point."
      submitLabel="Create revision"
      pendingLabel="Creating…"
      pending={pending}
      error={error}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="workspace-revision-message">Message</Label>
        <Textarea
          id="workspace-revision-message"
          data-autofocus
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          placeholder="Optional, e.g. counter testbench passing"
          maxLength={4000}
          rows={3}
        />
      </div>
    </CreateDialog>
  );
}
