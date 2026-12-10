import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { ErrorBanner } from "@/components/ErrorBanner";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { type RefundMode, type Sale, type SaleReturn, pos } from "@/lib/pos";
import { customers, products } from "@/lib/resources";
import { useToast } from "@/lib/toast";

import { NewReturnDialog } from "./SaleReturnsPage";
import { CancelModal, PayModal } from "./saleDialogs";

const PAYMENT_LABEL: Record<string, string> = {
  CASH: "Comptant",
  CREDIT: "Crédit",
  MIXED: "Mixte",
};

const REFUND_LABEL: Record<RefundMode, string> = {
  CASH: "Espèces",
  MOBILE_MONEY: "Mobile money",
  CREDIT_NOTE: "Avoir",
};

/** Détail d'une vente (§13.6) : parcours init → (modifier) → encaisser → livrer, puis retours.
 *  Chaque transition passe par son action dédiée ; le serveur tranche (statut, montants). */
export function SaleDetailPage() {
  const { id } = useParams();
  const saleId = Number(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();

  const canEdit = can(privileges, "sale.create");
  const canPay = can(privileges, "sale.pay");
  const canDeliver = can(privileges, "sale.deliver");
  const canCancel = can(privileges, "sale.cancel");
  const canReturn = can(privileges, "sale_return.create");

  const saleQuery = useQuery({ queryKey: ["sales", saleId], queryFn: () => pos.sales.get(saleId) });
  const productList = useList(products, { page: 1 });
  const customerList = useList(customers, { page: 1 });
  const productName = (pid: number) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? `#${pid}`;

  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [returning, setReturning] = useState(false);

  const deliver = useMutation({
    mutationFn: () => pos.sales.deliver(saleId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sales"] });
      toast.success("Vente livrée.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const sale = saleQuery.data;
  if (saleQuery.error) return <ErrorBanner error={saleQuery.error} />;
  if (!sale) return <p>Chargement…</p>;

  const customerName = sale.customer
    ? (customerList.data?.results.find((c) => c.id === sale.customer)?.name ?? `#${sale.customer}`)
    : "—";
  const totalLines = sale.lines.reduce((s, l) => s + l.lineAmount, 0);
  const isInit = sale.status === "init";
  const isSettled = sale.status === "paid" || sale.status === "booked";

  return (
    <section>
      <div className="page-header">
        <h1>
          Vente {sale.reference ?? `brouillon #${sale.id}`} <StatusBadge status={sale.status} />
        </h1>
        <button className="btn-secondary" onClick={() => navigate("/sales")}>
          ← Ventes
        </button>
      </div>

      <dl className="doc-meta">
        <div>
          <dt>Date</dt>
          <dd>{sale.saleDate}</dd>
        </div>
        <div>
          <dt>Type</dt>
          <dd>{sale.type === "wholesale" ? "Gros" : "Détail"}</dd>
        </div>
        <div>
          <dt>Client</dt>
          <dd>{customerName}</dd>
        </div>
        {isSettled && (
          <>
            <div>
              <dt>Règlement</dt>
              <dd>{sale.paymentType ? PAYMENT_LABEL[sale.paymentType] : "—"}</dd>
            </div>
            <div>
              <dt>Payé</dt>
              <dd>
                <MoneyDisplay amount={sale.paidAmount} />
              </dd>
            </div>
          </>
        )}
      </dl>

      <div className="doc-actions">
        {isInit && canPay && <button onClick={() => setPaying(true)}>Encaisser</button>}
        {isInit && canEdit && (
          <button className="btn-secondary" onClick={() => navigate(`/sales/${sale.id}/edit`)}>
            Modifier
          </button>
        )}
        {sale.status === "paid" && canDeliver && (
          <button onClick={() => deliver.mutate()} disabled={deliver.isPending}>
            Livrer
          </button>
        )}
        {sale.status === "booked" && canReturn && (
          <button
            onClick={() => setReturning(true)}
            disabled={!sale.lines.some((l) => (l.returnableQuantity ?? 0) > 0)}
            title="Retour client sur vente livrée (RG-V9)"
          >
            Retour
          </button>
        )}
        {sale.status !== "cancelled" && canCancel && (
          <button className="btn-secondary btn-danger" onClick={() => setCancelling(true)}>
            Annuler la vente
          </button>
        )}
      </div>

      <DataTable
        rows={sale.lines}
        emptyLabel="Aucune ligne."
        columns={[
          { key: "product", header: "Produit", render: (l) => productName(l.product) },
          { key: "quantity", header: "Qté", align: "right" },
          {
            key: "unitPrice",
            header: "P.U.",
            align: "right",
            render: (l) => <MoneyDisplay amount={l.unitPrice} />,
          },
          {
            key: "discountAmount",
            header: "Remise",
            align: "right",
            render: (l) => (l.discountAmount ? <MoneyDisplay amount={l.discountAmount} /> : "—"),
          },
          {
            key: "lineAmount",
            header: "Montant",
            align: "right",
            render: (l) => <MoneyDisplay amount={l.lineAmount} />,
          },
        ]}
      />
      <div className="pos-total">
        <span>Σ lignes</span>
        <MoneyDisplay amount={totalLines} />
      </div>
      {sale.discountAmount > 0 && (
        <div className="pos-total">
          <span>Remise globale</span>
          <MoneyDisplay amount={-sale.discountAmount} />
        </div>
      )}
      <div className="pos-total">
        <span>
          <strong>Total</strong>
        </span>
        <strong>
          <MoneyDisplay amount={sale.totalAmount} />
        </strong>
      </div>

      {isSettled && <ReturnsSection sale={sale} productName={productName} />}

      {paying && <PayModal sale={sale} onClose={() => setPaying(false)} />}
      {cancelling && <CancelModal sale={sale} onClose={() => setCancelling(false)} />}
      {returning && <NewReturnDialog sale={sale} onClose={() => setReturning(false)} />}
    </section>
  );
}

/** Retours de la vente (RG-V9) : visibles dès l'encaissement, créables une fois la vente livrée. */
function ReturnsSection({ sale, productName }: { sale: Sale; productName: (id: number) => string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const canCreate = can(privileges, "sale_return.create");
  const canValidate = can(privileges, "sale_return.validate");
  const [creating, setCreating] = useState(false);

  const list = useQuery({ queryKey: ["sale-returns"], queryFn: () => pos.returns.list() });
  const returns = (list.data?.results ?? []).filter((r) => r.sale === sale.id);

  const validate = useMutation({
    mutationFn: (rid: number) => pos.returns.validate(rid),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sale-returns"] });
      void qc.invalidateQueries({ queryKey: ["sales"] });
      void qc.invalidateQueries({ queryKey: ["receivables"] });
      toast.success("Retour validé.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const isBooked = sale.status === "booked";
  const hasReturnable = sale.lines.some((l) => (l.returnableQuantity ?? 0) > 0);

  return (
    <div className="doc-section">
      <div className="page-header">
        <h2>Retours / avoirs</h2>
        {isBooked && canCreate && hasReturnable && (
          <button onClick={() => setCreating(true)}>Nouveau retour</button>
        )}
      </div>
      {!isBooked && (
        <p className="muted">Les retours sont possibles une fois la vente livrée (RG-V9).</p>
      )}
      {isBooked && !hasReturnable && returns.length > 0 && (
        <p className="muted">Toutes les quantités vendues ont déjà été retournées.</p>
      )}

      <DataTable<SaleReturn>
        rows={returns}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucun retour sur cette vente."
        columns={[
          { key: "reference", header: "Référence", render: (r) => r.reference ?? "— (brouillon)" },
          { key: "returnDate", header: "Date" },
          { key: "status", header: "Statut", render: (r) => <StatusBadge status={r.status} /> },
          {
            key: "lines",
            header: "Produits",
            render: (r) => r.lines.map((l) => `${productName(l.product)} × ${l.quantity}`).join(", "),
          },
          { key: "refundMode", header: "Remboursement", render: (r) => REFUND_LABEL[r.refundMode] },
          {
            key: "totalAmount",
            header: "Montant",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.totalAmount} />,
          },
        ]}
        rowActions={(r) =>
          r.status === "DRAFT" && canValidate ? (
            <button className="btn-link" onClick={() => validate.mutate(r.id)} disabled={validate.isPending}>
              Valider
            </button>
          ) : null
        }
      />

      {creating && <NewReturnDialog sale={sale} onClose={() => setCreating(false)} />}
    </div>
  );
}
