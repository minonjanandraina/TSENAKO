// Store des notifications éphémères (succès / erreur). Le rendu est assuré par <Toaster/>.
import { create } from "zustand";

export type ToastKind = "success" | "error";
export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}

interface ToastState {
  toasts: Toast[];
  push: (kind: ToastKind, message: string) => void;
  dismiss: (id: number) => void;
}

let seq = 0;

export const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  push: (kind, message) =>
    set((s) => ({ toasts: [...s.toasts, { id: ++seq, kind, message }] })),
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

/** Helpers d'émission : `const toast = useToast(); toast.success("Enregistré")`. */
export function useToast() {
  const push = useToastStore((s) => s.push);
  return {
    success: (message: string) => push("success", message),
    error: (message: string) => push("error", message),
  };
}
