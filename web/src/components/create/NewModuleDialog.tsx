import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createModule } from "../../services/rtl";
import { CreateDialog } from "./CreateDialog";
import { NameDescriptionFields, useNameDescription } from "./NameDescriptionFields";

interface NewModuleDialogProps {
  projectId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}

export function NewModuleDialog({
  projectId,
  open,
  onOpenChange,
  onCreated,
}: NewModuleDialogProps) {
  const fields = useNameDescription();
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation(
    (input: { name: string; description: string | null }) =>
      createModule(projectId, input),
  );

  async function handleSubmit() {
    if (!fields.trimmedName) {
      setError("Module name is required.");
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
      title="New module"
      description="Modules track RTL revisions and their deliverables."
      submitLabel="Create module"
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
