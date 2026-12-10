import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { useList } from "@/lib/hooks";
import { errorMessage } from "@/lib/errors";
import { type CreateReturnInput, type RefundMode, type Sale, type SaleReturn, pos } from "@/lib/pos";
import { products } from "@/lib/resources";
import { useToast } from "@/lib/toast";

/** Retours client / avoirs (§13.6, RG-V9/M8) : créer un retour sur vente livrée puis le valider. */
export function SaleReturnsPage() {
  const privileges = usePrivileges();
  const canCreate = can(privileges, "sale_return.create");
  const canValidate = can(privileges, "sale_return.validate");
  const qc = useQueryClient();
  const toast = useToast();

  const list = useQuery({ queryKey: ["sale-returns"], queryFn: () => pos.returns.list() });
  const productList = useList(products, { page: 1 });
  const productName = (id: number) =>
    productList.data?.results.find((p) => p.id === id)?.name ?? `#${id}`;

  const [creating, setCreating] = useState(false);

  const validate = useMutation({
    mutationFn: (id: number) => pos.returns.validate(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sale-returns"] });
      void qc.invalidateQueries({ queryKey: ["sales"] });
      void qc.invalidateQueries({ queryKey: ["receivables"] });
      toast.success("Retour validé.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const REFUND_LABEL: Record<RefundMode, string> = {
    CASH: "Espèces",
    MOBILE_MONEY: "Mobile money",
    CREDIT_NOTE: "Avoir",
  };

  return (
    <section>
      <div className="page-header">
        <h1>Retours / avoirs</h1>
        {canCreate && <button onClick={() => setCreating(true)}>Nouveau retour</button>}
      </div>

      <DataTable<SaleReturn>
        rows={list.data?.results}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucun retour."
        columns={[
          { key: "reference", header: "Référence", render: (r) => r.reference ?? "— (brouillon)" },
          { key: "returnDate", header: "Date" },
          { key: "status", header: "Statut", render: (r) => <StatusBadge status={r.status} /> },
          { key: "refundMode", header: "Remboursement", render: (r) => REFUND_LABEL[r.refundMode] },
          {
            key: "totalAmount",
            header: "Montant",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.totalAmount} />,
          },
        ]}
        rowActions={(r) => (
          <>
            {r.status === "DRAFT" && canValidate && (
              <button
                className="btn-link"
                onClick={() => validate.mutate(r.id)}
                disabled={validate.isPending}
              >
                Valider
              </button>
            )}
            <span className="muted" title="Produits retournés">
              {r.lines.map((l) => productName(l.product)).join(", ")}
            </span>
          </>
        )}
      />

      {creating && <NewReturnDialog onClose={() => setCreating(false)} />}
    </section>
  );
}

const REFUND_OPTIONS: { value: RefundMode; label: string }[] = [
  { value: "CASH", label: "Espèces (caisse)" },
  { value: "MOBILE_MONEY", label: "Mobile money (caisse)" },
  { value: "CREDIT_NOTE", label: "Avoir (réduit l'encours client)" },
];

/** Création d'un retour : vente livrée → lignes ≤ returnableQuantity, motif, mode de remboursement.
 *  Avec `sale`, la vente est imposée (ouverture depuis le détail d'une vente). */
export function NewReturnDialog({ onClose, sale: fixedSale }: { onClose: () => void; sale?: Sale }) {
  const qc = useQueryClient();
  const toast = useToast();
  const salesQuery = useQuery({
    queryKey: ["sales"],
    queryFn: () => pos.sales.list(),
    enabled: !fixedSale,
  });
  const sessionsQuery = useQuery({ queryKey: ["cash-sessions"], queryFn: () => pos.sessions.list() });
  const productList = useList(products, { page: 1 });
  const productName = (id: number) =>
    productList.data?.results.find((p) => p.id === id)?.name ?? `#${id}`;

  // Seules les ventes livrées avec au moins une ligne encore retournable (RG-V9).
  const returnableSales = (fixedSale ? [fixedSale] : (salesQuery.data?.results ?? [])).filter(
    (s) => s.status === "booked" && s.lines.some((l) => (l.returnableQuantity ?? 0) > 0),
  );
  const openSessions = (sessionsQuery.data?.results ?? []).filter((s) => s.status === "OPEN");

  const [saleId, setSaleId] = useState<number | "">(fixedSale?.id ?? "");
  const [qty, setQty] = useState<Record<number, number>>({});
  const [reason, setReason] = useState("");
  const [refundMode, setRefundMode] = useState<RefundMode>("CASH");
  const [sessionId, setSessionId] = useState<number | "">("");

  const sale: Sale | undefined = returnableSales.find((s) => s.id === saleId);
  const needsSession = refundMode === "CASH" || refundMode === "MOBILE_MONEY";

  const create = useMutation({
    mutationFn: (body: CreateReturnInput) => pos.returns.create(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sale-returns"] });
      void qc.invalidateQueries({ queryKey: ["sales"] });
      toast.success("Retour créé (brouillon).");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const chosenLines = useMemo(
    () =>
      (sale?.lines ?? [])
        .map((l) => ({ saleLineId: l.id, quantity: qty[l.id] ?? 0 }))
        .filter((l) => l.quantity > 0),
    [sale, qty],
  );

  function submit() {
    if (!sale) {
      toast.error("Choisissez une vente.");
      return;
    }
    if (chosenLines.length === 0) {
      toast.error("Indiquez au moins une quantité à retourner.");
      return;
    }
    if (!reason.trim()) {
      toast.error("Motif obligatoire (RG-V9).");
      return;
    }
    if (needsSession && !sessionId) {
      toast.error("Remboursement en caisse : session ouverte requise.");
      return;
    }
    const body: CreateReturnInput = {
      saleId: sale.id,
      lines: chosenLines,
      reason: reason.trim(),
      refundMode,
    };
    if (needsSession && sessionId) body.cashSessionId = Number(sessionId);
    create.mutate(body);
  }

  return (
    <Modal title={fixedSale ? `Retour — ${fixedSale.reference ?? `vente #${fixedSale.id}`}` : "Nouveau retour"} open onClose={onClose}>
      <div className="crud-form">
        <label className="field">
          <span className="field-label">
            Vente livrée<span className="req"> *</span>
          </span>
          <select
            value={saleId}
            disabled={!!fixedSale}
            onChange={(e) => {
              setSaleId(e.target.value ? Number(e.target.value) : "");
              setQty({});
            }}
          >
            <option value="">—</option>
            {returnableSales.map((s) => (
              <option key={s.id} value={s.id}>
                {s.reference ?? `Vente #${s.id}`} · {s.saleDate} · {s.totalAmount} Ar
              </option>
            ))}
          </select>
          {returnableSales.length === 0 && (
            <span className="field-help">Aucune vente livrée retournable.</span>
          )}
        </label>

        {sale && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Produit</th>
                <th className="col-right">Retournable</th>
                <th className="col-right">À retourner</th>
              </tr>
            </thead>
            <tbody>
              {sale.lines
                .filter((l) => (l.returnableQuantity ?? 0) > 0)
                .map((l) => (
                  <tr key={l.id}>
                    <td>{productName(l.product)}</td>
                    <td className="col-right">{l.returnableQuantity}</td>
                    <td className="col-right">
                      <input
                        type="text"
                        inputMode="decimal"
                        aria-label={`Quantité à retourner — ${productName(l.product)}`}
                        style={{ width: 70 }}
                        value={qty[l.id] ?? ""}
                        onChange={(e) => {
                          const max = l.returnableQuantity ?? 0;
                          const v = Math.min(max, Math.max(0, Number(e.target.value.replace(",", ".")) || 0));
                          setQty((q) => ({ ...q, [l.id]: v }));
                        }}
                      />
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}

        <label className="field">
          <span className="field-label">
            Motif<span className="req"> *</span>
          </span>
          <input type="text" value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>

        <label className="field">
          <span className="field-label">Mode de remboursement</span>
          <select value={refundMode} onChange={(e) => setRefundMode(e.target.value as RefundMode)}>
            {REFUND_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>

        {needsSession && (
          <label className="field">
            <span className="field-label">
              Session de caisse<span className="req"> *</span>
            </span>
            <select value={sessionId} onChange={(e) => setSessionId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">—</option>
              {openSessions.map((s) => (
                <option key={s.id} value={s.id}>
                  Session #{s.id}
                </option>
              ))}
            </select>
            {openSessions.length === 0 && (
              <span className="field-help">Aucune session ouverte : ouvrez-en une pour rembourser en espèces.</span>
            )}
          </label>
        )}

        <p className="field-help">Les montants (au prorata du prix de vente) sont calculés par le serveur (RG-M8).</p>

        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={create.isPending}>
            Annuler
          </button>
          <button type="button" onClick={submit} disabled={create.isPending}>
            {create.isPending ? "Création…" : "Créer le retour"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
