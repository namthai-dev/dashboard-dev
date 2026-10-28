import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createWorkspace } from "../../services/workspaces";
import { CreateDialog } from "./CreateDialog";
import { NameDescriptionFields, useNameDescription } from "./NameDescriptionFields";

interface NewWorkspaceDialogProps {
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: (workspaceId: string) => void;
}

export function NewWorkspaceDialog({
  projectId,
  open,
  onOpenChange,
  onCreated,
}: NewWorkspaceDialogProps) {
  const fields = useNameDescription();
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation(
    (input: { name: string; description: string | null }) =>
      createWorkspace(projectId, input),
  );

  async function handleSubmit() {
    if (!fields.trimmedName) {
      setError("Workspace name is required.");
      return;
    }

    setError(null);
    const result = await run({
      name: fields.trimmedName,
      description: fields.trimmedDescription,
    });

    if (result.ok) {
      fields.reset();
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
      title="New HDL workspace"
      description="A workspace holds RTL sources and the jobs run against them."
      submitLabel="Create workspace"
      pendingLabel="Creating…"
      pending={pending}
      error={error}
      onSubmit={handleSubmit}
    >
      <NameDescriptionFields
        name={fields.name}
        description={fields.description}
        onNameChange={fields.setName}
        onDescriptionChange={fields.setDescription}
      />
    </CreateDialog>
  );
}
