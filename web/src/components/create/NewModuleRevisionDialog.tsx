import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createRevision } from "../../services/rtl";
import type { CreateRevisionInput } from "../../types";
import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

interface NewModuleRevisionDialogProps {
  moduleId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated: () => void;
}

export function NewModuleRevisionDialog({
  moduleId,
  open,
  onOpenChange,
  onCreated,
}: NewModuleRevisionDialogProps) {
  const [commitId, setCommitId] = useState("");
  const [branch, setBranch] = useState("");
  const [sourceFiles, setSourceFiles] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation((input: CreateRevisionInput) =>
    createRevision(moduleId, input),
  );

  async function handleSubmit() {
    const files = sourceFiles
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);

    if (!commitId.trim() || !branch.trim()) {
      setError("Commit and branch are required.");
      return;
    }
    if (files.length === 0) {
      setError("List at least one source file, one per line.");
      return;
    }

    setError(null);
    const result = await run({
      commit_id: commitId.trim(),
      branch: branch.trim(),
      source_files: files,
      notes: notes.trim() || null,
    });

    if (result.ok) {
      setCommitId("");
      setBranch("");
      setSourceFiles("");
      setNotes("");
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
      title="New revision"
      description="Records a point in the source history that can be sealed and handed off."
      submitLabel="Create revision"
      pendingLabel="Creating…"
      pending={pending}
      error={error}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__row">
        <div className="create-dialog__field">
          <Label htmlFor="revision-commit">Commit</Label>
          <Input
            id="revision-commit"
            data-autofocus
            value={commitId}
            onChange={(event) => setCommitId(event.target.value)}
            placeholder="e.g. a1b2c3d"
            required
          />
        </div>
        <div className="create-dialog__field">
          <Label htmlFor="revision-branch">Branch</Label>
          <Input
            id="revision-branch"
            value={branch}
            onChange={(event) => setBranch(event.target.value)}
            placeholder="e.g. main"
            required
          />
        </div>
      </div>
      <div className="create-dialog__field">
        <Label htmlFor="revision-files">Source files</Label>
        <Textarea
          id="revision-files"
          value={sourceFiles}
          onChange={(event) => setSourceFiles(event.target.value)}
          placeholder={"One path per line\ne.g. rtl/top.sv"}
          rows={4}
        />
        <p className="create-dialog__hint">One path per line.</p>
      </div>
      <div className="create-dialog__field">
        <Label htmlFor="revision-notes">Notes</Label>
        <Textarea
          id="revision-notes"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Optional"
          rows={2}
        />
      </div>
    </CreateDialog>
  );
}
