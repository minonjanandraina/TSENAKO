import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { CrudForm, type FormValues } from "@/components/CrudForm";
import { Modal } from "@/components/Modal";
import { errorMessage } from "@/lib/errors";
import { type PayInput, type Sale, pos } from "@/lib/pos";
import { useToast } from "@/lib/toast";

/** Encaisser une vente `init` → `paid` (`POST /sales/{id}/pay`, RG-V4/V6/V13). */
export function PayModal({ sale, onClose }: { sale: Sale; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const openSessions = useQuery({
    queryKey: ["cash-sessions"],
    queryFn: () => pos.sessions.list(),
  });
  const sessions = (openSessions.data?.results ?? []).filter((s) => s.status === "OPEN");

  const pay = useMutation({
    mutationFn: (body: PayInput) => pos.sales.pay(sale.id, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sales"] });
      void qc.invalidateQueries({ queryKey: ["receivables"] });
      toast.success("Vente encaissée.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function submit(v: FormValues) {
    const paymentType = String(v.paymentType) as PayInput["paymentType"];
    const body: PayInput = { paymentType };
    if (paymentType === "MIXED") body.paidAmount = Number(v.paidAmount ?? 0);
    if (v.cashSessionId) body.cashSessionId = Number(v.cashSessionId);
    if (v.paymentMode) body.paymentMode = String(v.paymentMode);
    pay.mutate(body);
  }

  return (
    <Modal title={`Encaisser — ${sale.totalAmount} Ar`} open onClose={onClose}>
      {!sale.customer && (
        <p className="muted">Vente sans client : seul le paiement comptant (CASH) est possible (RG-V6).</p>
      )}
      <CrudForm
        fields={[
          {
            name: "paymentType",
            label: "Mode de règlement",
            type: "select",
            required: true,
            options: [
              { value: "CASH", label: "Comptant (CASH)" },
              { value: "CREDIT", label: "Crédit (client)" },
              { value: "MIXED", label: "Mixte (acompte + crédit)" },
            ],
          },
          {
            name: "paidAmount",
            label: "Acompte si mixte (Ar)",
            type: "money",
            help: "Requis uniquement pour un paiement mixte (0 < acompte < total).",
          },
          {
            name: "cashSessionId",
            label: "Session de caisse",
            type: "select",
            options: sessions.map((s) => ({ value: s.id, label: `Session #${s.id}` })),
            help: sessions.length === 0 ? "Aucune session ouverte : ouvrez-en une pour encaisser les espèces." : undefined,
          },
          {
            name: "paymentMode",
            label: "Moyen",
            type: "select",
            options: [
              { value: "CASH", label: "Espèces" },
              { value: "MOBILE_MONEY", label: "Mobile money" },
            ],
          },
        ]}
        submitting={pay.isPending}
        submitLabel="Encaisser"
        onSubmit={submit}
        onCancel={onClose}
      />
    </Modal>
  );
}

/** Annuler une vente avec motif (`POST /sales/{id}/cancel`, RG-V8). */
export function CancelModal({ sale, onClose }: { sale: Sale; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: (v: FormValues) => pos.sales.cancel(sale.id, { reason: String(v.reason ?? "") }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sales"] });
      toast.success("Vente annulée.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Modal title="Annuler la vente" open onClose={onClose}>
      <p className="muted">
        Stock remis si déjà livré, caisse remboursée si déjà encaissée (RG-V8). Motif obligatoire.
      </p>
      <CrudForm
        fields={[{ name: "reason", label: "Motif d'annulation", type: "text", required: true }]}
        submitting={cancel.isPending}
        submitLabel="Confirmer l'annulation"
        onSubmit={(v) => cancel.mutate(v)}
        onCancel={onClose}
      />
    </Modal>
  );
}
