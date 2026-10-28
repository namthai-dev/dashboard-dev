import { useState } from "react";

import { useMutation } from "../../hooks/useMutation";
import { createFile } from "../../services/workspaces";
import type { CreateWorkspaceFileInput, WorkspaceFileKind } from "../../types";
import { CreateDialog } from "./CreateDialog";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

const ALLOWED_EXTENSIONS = [
  ".v", ".vh", ".sv", ".svh", ".sdc", ".tcl", ".ys", ".md", ".f",
];

interface NewEntryDialogProps {
  workspaceId: string;
  open: boolean;
  kind: WorkspaceFileKind;
  initialPath: string;
  onOpenChange: (open: boolean) => void;
  onCreated: (fileId: string) => void;
}

/** Mirrors the server's path rules so obvious mistakes fail fast. */
function validatePath(path: string, kind: WorkspaceFileKind): string | null {
  if (!path) {
    return "Path is required.";
  }
  if (path.startsWith("/") || path.endsWith("/")) {
    return "Path must not start or end with a slash.";
  }
  if (path.includes("//") || path.includes("\\")) {
    return "Path must use single forward slashes.";
  }

  const segments = path.split("/");
  if (segments.length > 10) {
    return "Path must have at most 10 segments.";
  }
  if (segments.some((segment) => !/^[A-Za-z0-9._-]{1,100}$/.test(segment))) {
    return "Each segment may contain only letters, digits, dot, dash, and underscore.";
  }
  if (segments.some((segment) => segment === "." || segment === "..")) {
    return "Path segments cannot be . or ..";
  }
  if (path === "project.yaml" || path.startsWith("project.yaml/")) {
    return "project.yaml is reserved.";
  }
  if (
    kind === "FILE" &&
    !ALLOWED_EXTENSIONS.some((extension) => path.endsWith(extension))
  ) {
    return `Files must end with ${ALLOWED_EXTENSIONS.join(", ")}.`;
  }

  return null;
}

export function NewEntryDialog({
  workspaceId,
  open,
  kind,
  initialPath,
  onOpenChange,
  onCreated,
}: NewEntryDialogProps) {
  const [path, setPath] = useState(initialPath);
  const [content, setContent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { run, pending } = useMutation((input: CreateWorkspaceFileInput) =>
    createFile(workspaceId, input),
  );
  const isFile = kind === "FILE";

  async function handleSubmit() {
    const trimmed = path.trim();
    const invalid = validatePath(trimmed, kind);
    if (invalid) {
      setError(invalid);
      return;
    }

    setError(null);
    const result = await run({
      path: trimmed,
      kind,
      content: isFile ? content : null,
    });

    if (result.ok) {
      setPath("");
      setContent("");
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
      title={isFile ? "New file" : "New folder"}
      submitLabel={isFile ? "Create file" : "Create folder"}
      pendingLabel="Creating…"
      pending={pending}
      error={error}
      onSubmit={handleSubmit}
    >
      <div className="create-dialog__field">
        <Label htmlFor="entry-path">Path</Label>
        <Input
          id="entry-path"
          data-autofocus
          value={path}
          onChange={(event) => setPath(event.target.value)}
          placeholder={isFile ? "e.g. rtl/top.sv" : "e.g. rtl/uart"}
          required
        />
        <p className="create-dialog__hint">
          {isFile
            ? `Relative path ending in ${ALLOWED_EXTENSIONS.join(", ")}.`
            : "Relative folder path. Parent folders are created automatically."}
        </p>

      </div>
      {isFile && (
        <div className="create-dialog__field">
          <Label htmlFor="entry-content">Content</Label>
          <Textarea
            id="entry-content"
            value={content}
            onChange={(event) => setContent(event.target.value)}
            placeholder="Optional"
            rows={5}
          />
        </div>
      )}
    </CreateDialog>
  );
}
