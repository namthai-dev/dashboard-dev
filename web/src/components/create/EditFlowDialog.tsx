import { useState } from "react";

import { CreateDialog } from "./CreateDialog";
import { putFlow } from "../../services/flow";
import type { FlowStageConfig, FlowStageName, ProjectFlow } from "../../types";

const CATALOG: FlowStageName[] = [
  "RTL",
  "DV",
  "SYNTHESIS",
  "DFT",
  "STA",
  "PNR",
  "SIGNOFF",
];

function hasCycle(
  requires: Map<FlowStageName, FlowStageName[]>,
): boolean {
  const visiting = new Set<FlowStageName>();
  const visited = new Set<FlowStageName>();

  function visit(node: FlowStageName): boolean {
    if (visiting.has(node)) {
      return true;
    }
    if (visited.has(node)) {
      return false;
    }
    visiting.add(node);
    for (const dependency of requires.get(node) ?? []) {
      if (visit(dependency)) {
        return true;
      }
    }
    visiting.delete(node);
    visited.add(node);
    return false;
  }

  return [...requires.keys()].some(visit);
}

interface EditFlowDialogProps {
  projectId: string;
  flow: ProjectFlow;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (flow: ProjectFlow) => void;
}

/** Edits which stages a project's flow contains and what each requires. */
export function EditFlowDialog({
  projectId,
  flow,
  open,
  onOpenChange,
  onSaved,
}: EditFlowDialogProps) {
  const [selected, setSelected] = useState<Set<FlowStageName>>(
    () => new Set(flow.stages.map((item) => item.stage)),
  );
  const [requires, setRequires] = useState<
    Map<FlowStageName, FlowStageName[]>
  >(() => new Map(flow.stages.map((item) => [item.stage, item.requires])));
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggleStage(stage: FlowStageName) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(stage)) {
        next.delete(stage);
        setRequires((dependencies) => {
          const cleaned = new Map(dependencies);
          cleaned.delete(stage);
          for (const [key, values] of cleaned) {
            cleaned.set(
              key,
              values.filter((value) => value !== stage),
            );
          }
          return cleaned;
        });
      } else {
        next.add(stage);
        setRequires((dependencies) => {
          const nextDependencies = new Map(dependencies);
          nextDependencies.set(stage, []);
          return nextDependencies;
        });
      }
      return next;
    });
  }

  function toggleRequires(stage: FlowStageName, dependency: FlowStageName) {
    setRequires((current) => {
      const next = new Map(current);
      const existing = next.get(stage) ?? [];
      next.set(
        stage,
        existing.includes(dependency)
          ? existing.filter((value) => value !== dependency)
          : [...existing, dependency],
      );
      return next;
    });
  }

  function validationError(): string | null {
    if (selected.size === 0) {
      return "Select at least one stage.";
    }
    const graph = new Map(
      [...selected].map((stage) => [
        stage,
        (requires.get(stage) ?? []).filter((value) => selected.has(value)),
      ]),
    );
    if (hasCycle(graph)) {
      return "The flow contains a cycle.";
    }
    return null;
  }

  async function handleSubmit() {
    const problem = validationError();
    if (problem) {
      setError(problem);
      return;
    }

    const stages: FlowStageConfig[] = CATALOG.filter((stage) =>
      selected.has(stage),
    ).map((stage) => ({
      stage,
      requires: (requires.get(stage) ?? []).filter((value) =>
        selected.has(value),
      ),
    }));

    setError(null);
    setPending(true);
    try {
      const saved = await putFlow(projectId, stages);
      onOpenChange(false);
      onSaved(saved);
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
      title="Edit flow"
      description="Choose the stages this project runs and what each depends on."
      submitLabel="Save flow"
      pendingLabel="Saving…"
      pending={pending}
      error={error}
      submitDisabled={validationError() !== null}
      onSubmit={handleSubmit}
    >
      {CATALOG.map((stage) => (
        <div className="create-dialog__field" key={stage}>
          <label>
            <input
              type="checkbox"
              checked={selected.has(stage)}
              onChange={() => toggleStage(stage)}
            />{" "}
            {stage}
          </label>
          {selected.has(stage) && (
            <div className="create-dialog__hint">
              {CATALOG.filter(
                (dependency) => dependency !== stage && selected.has(dependency),
              ).map((dependency) => (
                <label key={dependency}>
                  <input
                    type="checkbox"
                    checked={(requires.get(stage) ?? []).includes(dependency)}
                    onChange={() => toggleRequires(stage, dependency)}
                  />{" "}
                  {dependency}
                </label>
              ))}
            </div>
          )}
        </div>
      ))}
    </CreateDialog>
  );
}
