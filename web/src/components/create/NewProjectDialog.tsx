import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createProject } from "../../services/projects";
import { CreateDialog } from "./CreateDialog";
import { NameDescriptionFields, useNameDescription } from "./NameDescriptionFields";

interface NewProjectDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}

export function NewProjectDialog({
  open,
  onOpenChange,
  onCreated,
}: NewProjectDialogProps) {
  const fields = useNameDescription();
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation(createProject);

  async function handleSubmit() {
    if (!fields.trimmedName) {
      setError("Project name is required.");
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
      onCreated();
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
      title="New project"
      description="A project groups the design flow from RTL to tapeout."
      submitLabel="Create project"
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
