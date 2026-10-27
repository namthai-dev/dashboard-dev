import { useEffect, useId, useRef, type ReactNode } from "react";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description?: ReactNode;
  confirmLabel: string;
  pending?: boolean;
  confirmDisabled?: boolean;
  error?: string | null;
  children?: ReactNode;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  pending = false,
  confirmDisabled = false,
  error = null,
  children,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) {
      return;
    }

    if (open && !dialog.open) {
      dialog.showModal();
      cancelRef.current?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      className="dialog"
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) {
          onCancel();
        }
      }}
    >
      <h2 className="dialog__title" id={titleId}>
        {title}
      </h2>
      {description && <p className="dialog__description">{description}</p>}
      {children && <div className="dialog__body">{children}</div>}
      {error && (
        <p className="form-error dialog__error" role="alert">
          {error}
        </p>
      )}
      <div className="dialog__actions">
        <button
          className="button button--ghost button--small"
          ref={cancelRef}
          type="button"
          onClick={onCancel}
          disabled={pending}
        >
          Cancel
        </button>
        <button
          className="button button--primary button--small"
          type="button"
          onClick={onConfirm}
          disabled={pending || confirmDisabled}
        >
          {pending ? "Please wait…" : confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
