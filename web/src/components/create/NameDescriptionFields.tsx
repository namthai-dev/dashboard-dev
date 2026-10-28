import { useState } from "react";

import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Textarea } from "../ui/textarea";

const NAME_MAX_LENGTH = 200;
const DESCRIPTION_MAX_LENGTH = 2000;

interface NameDescriptionFieldsProps {
  name: string;
  description: string;
  onNameChange: (value: string) => void;
  onDescriptionChange: (value: string) => void;
}

/** The name + description pair shared by projects, modules, and workspaces. */
export function NameDescriptionFields({
  name,
  description,
  onNameChange,
  onDescriptionChange,
}: NameDescriptionFieldsProps) {
  return (
    <>
      <div className="create-dialog__field">
        <Label htmlFor="create-name">Name</Label>
        <Input
          id="create-name"
          data-autofocus
          value={name}
          onChange={(event) => onNameChange(event.target.value)}
          maxLength={NAME_MAX_LENGTH}
          required
        />
      </div>
      <div className="create-dialog__field">
        <Label htmlFor="create-description">Description</Label>
        <Textarea
          id="create-description"
          value={description}
          onChange={(event) => onDescriptionChange(event.target.value)}
          placeholder="Optional"
          maxLength={DESCRIPTION_MAX_LENGTH}
          rows={3}
        />
      </div>
    </>
  );
}

export { DESCRIPTION_MAX_LENGTH, NAME_MAX_LENGTH };

/** Local state for the shared name + description pair. */
export function useNameDescription() {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  return {
    name,
    description,
    setName,
    setDescription,
    reset: () => {
      setName("");
      setDescription("");
    },
    trimmedName: name.trim(),
    trimmedDescription: description.trim() || null,
  };
}
