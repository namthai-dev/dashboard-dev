import { useState } from "react";

import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import {
  createSynthesisRun,
  prepareSynthesisRun,
} from "../../services/synthesis";
import type { HandoffDetail } from "../../types";

interface StartSynthesisDialogProps {
  handoff: HandoffDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: (runId: string) => void;
}

function suggestedTopModule(handoff: HandoffDetail): string {
  const testName = handoff.deliverable.evidence?.tests?.[0]?.name ?? "";
  return testName.endsWith("_tb") ? testName.slice(0, -3) : testName;
}

/**
 * Starts a synthesis run from an accepted DV handoff.
 *
 * The design's top module is not carried by a DV_RESULT envelope, so the run
 * asks for it and only pre-fills a best-effort guess from the testcase name.
 */
export function StartSynthesisDialog({
  handoff,
  open,
  onOpenChange,
  onStarted,
}: StartSynthesisDialogProps) {
  const [topModule, setTopModule] = useState(() =>
    suggestedTopModule(handoff),
  );
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit() {
    const projectId = handoff.project_id;
    if (!projectId || !topModule.trim()) {
      setError("A top module is required.");
      return;
    }

    setError(null);
    setPending(true);
    try {
      const run = await createSynthesisRun({
        project_id: projectId,
        handoff_id: handoff.id,
        deliverable_id: handoff.deliverable_id,
        top_module: topModule.trim(),
      });
      try {
        await prepareSynthesisRun(run.id, handoff.deliverable);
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
      title="Start synthesis"
      description="Synthesizes the accepted DV deliverable with Yosys."
      submitLabel="Start synthesis"
      pendingLabel="Starting…"
      pending={pending}
      error={error}
      submitDisabled={!topModule.trim()}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="synthesis-top-module">Top module</Label>
        <Input
          id="synthesis-top-module"
          data-autofocus
          value={topModule}
          onChange={(event) => setTopModule(event.target.value)}
          placeholder="counter"
          maxLength={200}
          required
        />
      </div>
    </CreateDialog>
  );
}
