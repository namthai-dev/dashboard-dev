import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { updateWorkspace } from "../../services/workspaces";
import type { UpdateWorkspaceInput, WorkspaceDetail } from "../../types";
import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

const MODULE_NAME = /^[A-Za-z_][A-Za-z0-9_$]*$/;

interface EditWorkspaceDialogProps {
  workspace: WorkspaceDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (workspace: WorkspaceDetail) => void;
}

/** Edits workspace metadata and the two top-module settings. */
export function EditWorkspaceDialog({
  workspace,
  open,
  onOpenChange,
  onSaved,
}: EditWorkspaceDialogProps) {
  const [name, setName] = useState(workspace.name);
  const [description, setDescription] = useState(workspace.description ?? "");
  const [topModule, setTopModule] = useState(workspace.top_module ?? "");
  const [simulationTopModule, setSimulationTopModule] = useState(
    workspace.simulation_top_module ?? "",
  );
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation((input: UpdateWorkspaceInput) =>
    updateWorkspace(workspace.id, input),
  );

  async function handleSubmit() {
    const trimmedName = name.trim();
    const trimmedTop = topModule.trim();
    const trimmedSimulationTop = simulationTopModule.trim();

    if (!trimmedName) {
      setError("Workspace name is required.");
      return;
    }
    if (trimmedTop && !MODULE_NAME.test(trimmedTop)) {
      setError("Top module must be a valid HDL identifier.");
      return;
    }
    if (trimmedSimulationTop && !MODULE_NAME.test(trimmedSimulationTop)) {
      setError("Simulation top module must be a valid HDL identifier.");
      return;
    }

    setError(null);
    const result = await run({
      name: trimmedName,
      description: description.trim() || null,
      top_module: trimmedTop || null,
      simulation_top_module: trimmedSimulationTop || null,
    });

    if (result.ok) {
      onOpenChange(false);
      onSaved(result.value);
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
      title="Workspace settings"
      description="Name, description, and the modules jobs use by default."
      submitLabel="Save settings"
      pendingLabel="Saving…"
      pending={pending}
      error={error}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="workspace-name">Name</Label>
        <Input
          id="workspace-name"
          data-autofocus
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={200}
          required
        />
      </div>
      <div className="create-dialog__field">
        <Label htmlFor="workspace-description">Description</Label>
        <Textarea
          id="workspace-description"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Optional"
          maxLength={2000}
          rows={2}
        />
      </div>
      <div className="create-dialog__row">
        <div className="create-dialog__field">
          <Label htmlFor="workspace-top-module">Top module</Label>
          <Input
            id="workspace-top-module"
            value={topModule}
            onChange={(event) => setTopModule(event.target.value)}
            placeholder="e.g. top"
            maxLength={200}
          />
        </div>
        <div className="create-dialog__field">
          <Label htmlFor="workspace-sim-top-module">Simulation top module</Label>
          <Input
            id="workspace-sim-top-module"
            value={simulationTopModule}
            onChange={(event) => setSimulationTopModule(event.target.value)}
            placeholder="e.g. tb_top"
            maxLength={200}
          />
        </div>
      </div>
    </CreateDialog>
  );
}
