import type { ReactNode } from "react";

import { Modal } from "./Modal";

interface ConfirmDialogProps {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  pending?: boolean;
  danger?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

/** Confirmation d'une action sensible (révocation, désactivation, clôture…), conception §6. */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  pending,
  danger,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  return (
    <Modal title={title} open onClose={onClose}>
      {children}
      <div className="form-actions">
        <button type="button" className="btn-secondary" onClick={onClose} disabled={pending}>
          Annuler
        </button>
        <button
          type="button"
          className={danger ? "btn-danger-solid" : undefined}
          onClick={onConfirm}
          disabled={pending}
        >
          {pending ? "En cours…" : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
