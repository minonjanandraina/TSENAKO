// Rendu de la pile de notifications éphémères (store dans `@/lib/toast`).
import { useEffect } from "react";

import { type Toast, useToastStore } from "@/lib/toast";

/** Rendu de la pile de toasts (monté une fois dans le Layout). */
export function Toaster() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);
  return (
    <div className="toaster" role="status" aria-live="polite">
      {toasts.map((t) => (
        <ToastItem key={t.id} toast={t} onDismiss={() => dismiss(t.id)} />
      ))}
    </div>
  );
}

function ToastItem({ toast, onDismiss }: { toast: Toast; onDismiss: () => void }) {
  useEffect(() => {
    const timer = setTimeout(onDismiss, 4000);
    return () => clearTimeout(timer);
  }, [onDismiss]);
  return (
    <div className={`toast toast-${toast.kind}`}>
      <span>{toast.message}</span>
      <button className="toast-close" onClick={onDismiss} aria-label="Fermer">
        ×
      </button>
    </div>
  );
}
