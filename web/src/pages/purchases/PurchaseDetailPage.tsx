import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { CrudForm, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { DocSteps } from "@/components/DocSteps";
import { ErrorBanner } from "@/components/ErrorBanner";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { pos } from "@/lib/pos";
import {
  ADVANCEABLE,
  PURCHASE_STATUS_LABEL,
  type PaymentMode,
  type Purchase,
  type PurchaseLine,
  type PurchaseStatus,
  purchases,
} from "@/lib/purchases";
import { products, storages, suppliers } from "@/lib/resources";
import { useToast } from "@/lib/toast";
import { parseQty } from "@/pages/stock/stockInput";

const CYCLE: PurchaseStatus[] = [
  "DRAFT",
  "ORDERED",
  "PURCHASED",
  "LABELED",
  "DELIVERED",
  "RECEIVED",
];
const STEPS = CYCLE.map((s) => ({ status: s, label: PURCHASE_STATUS_LABEL[s] }));

/** Détail d'un achat (§13.8) : cycle brouillon → commandé → … → livré (« Avancer », RG-A1),
 *  puis réception en place (quantités reçues ≠ commandé possibles, RG-A4 ; entrée en stock au
 *  CMUP), paiement fournisseur et annulation tant que non réceptionné (RG-A5). */
export function PurchaseDetailPage() {
  const { id } = useParams();
  const purchaseId = Number(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const canBuy = can(privileges, "purchase.manage");
  const canReceive = can(privileges, "purchase.receive");
  const canCancel = can(privileges, "purchase.cancel");

  const query = useQuery({
    queryKey: ["purchases", purchaseId],
    queryFn: () => purchases.get(purchaseId),
  });
  const supplierList = useList(suppliers, { page: 1 });
  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const productName = (pid: number) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? `#${pid}`;

  // Réception en place : les quantités reçues se saisissent directement dans le tableau.
  const [receiving, setReceiving] = useState<Record<number, number> | null>(null);
  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  function done(msg: string) {
    void qc.invalidateQueries({ queryKey: ["purchases"] });
    void qc.invalidateQueries({ queryKey: ["payables"] });
    void qc.invalidateQueries({ queryKey: ["stocks"] });
    void qc.invalidateQueries({ queryKey: ["stock-report"] });
    toast.success(msg);
  }
  const advance = useMutation({
    mutationFn: () => purchases.advance(purchaseId),
    onSuccess: (p) => done(`Achat passé à « ${PURCHASE_STATUS_LABEL[p.status] ?? p.status} ».`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const receive = useMutation({
    mutationFn: (qty: Record<number, number>) =>
      purchases.receive(purchaseId, { receivedQuantities: qty }),
    onSuccess: () => {
      setReceiving(null);
      done("Réception enregistrée (entrée en stock).");
    },
  });

  const purchase = query.data;
  if (query.error) return <ErrorBanner error={query.error} />;
  if (!purchase) return <p>Chargement…</p>;

  const supplierName =
    supplierList.data?.results.find((s) => s.id === purchase.supplier)?.name ??
    `#${purchase.supplier}`;
  const storageName =
    storageList.data?.results.find((s) => s.id === purchase.storage)?.name ??
    `#${purchase.storage}`;
  const nextStatus = CYCLE[CYCLE.indexOf(purchase.status) + 1];
  const isOpen = purchase.status !== "RECEIVED" && purchase.status !== "CANCELLED";

  return (
    <section>
      <div className="page-header">
        <h1>
          Achat {purchase.reference ?? `brouillon #${purchase.id}`}{" "}
          <StatusBadge status={purchase.status} />
        </h1>
        <button className="btn-secondary" onClick={() => navigate("/purchases")}>
          ← Achats
        </button>
      </div>

      <dl className="doc-meta">
        <div>
          <dt>Fournisseur</dt>
          <dd>{supplierName}</dd>
        </div>
        <div>
          <dt>Dépôt destinataire</dt>
          <dd>{storageName}</dd>
        </div>
        <div>
          <dt>Commandé le</dt>
          <dd>{purchase.orderDate ?? "—"}</dd>
        </div>
        <div>
          <dt>Livré le</dt>
          <dd>{purchase.deliveredDate ?? "—"}</dd>
        </div>
        <div>
          <dt>Réceptionné le</dt>
          <dd>{purchase.receivedDate ?? "—"}</dd>
        </div>
        {purchase.note && (
          <div>
            <dt>Note</dt>
            <dd>{purchase.note}</dd>
          </div>
        )}
      </dl>

      <DocSteps steps={STEPS} status={purchase.status} />

      {receiving === null ? (
        <div className="doc-actions">
          {canBuy && ADVANCEABLE.includes(purchase.status) && nextStatus && (
            <button onClick={() => advance.mutate()} disabled={advance.isPending}>
              Passer à « {PURCHASE_STATUS_LABEL[nextStatus]} »
            </button>
          )}
          {canReceive && purchase.status === "DELIVERED" && (
            <button
              onClick={() =>
                setReceiving(
                  Object.fromEntries(purchase.lines.map((l) => [l.id, l.quantityOrdered])),
                )
              }
            >
              Réceptionner
            </button>
          )}
          {canBuy && purchase.status !== "CANCELLED" && (
            <button className="btn-secondary" onClick={() => setPaying(true)}>
              Payer le fournisseur
            </button>
          )}
          {canCancel && isOpen && (
            <button className="btn-secondary btn-danger" onClick={() => setCancelling(true)}>
              Annuler l'achat
            </button>
          )}
        </div>
      ) : (
        <div className="doc-actions">
          <span className="muted">
            Saisissez les quantités reçues (peuvent différer du commandé, RG-A4) puis confirmez.
          </span>
          <button onClick={() => receive.mutate(receiving)} disabled={receive.isPending}>
            {receive.isPending ? "Réception…" : "Confirmer la réception"}
          </button>
          <button
            className="btn-secondary"
            onClick={() => setReceiving(null)}
            disabled={receive.isPending}
          >
            Annuler
          </button>
        </div>
      )}
      <ErrorBanner error={receive.error} />

      <DataTable<PurchaseLine>
        rows={purchase.lines}
        emptyLabel="Aucune ligne."
        columns={[
          { key: "product", header: "Produit", render: (l) => productName(l.product) },
          { key: "quantityOrdered", header: "Commandé", align: "right" },
          {
            key: "quantityReceived",
            header: "Reçu",
            align: "right",
            render: (l) =>
              receiving ? (
                <input
                  type="text"
                  inputMode="decimal"
                  className="input-qty"
                  aria-label={`Reçu — ${productName(l.product)}`}
                  value={receiving[l.id] ?? ""}
                  onChange={(e) =>
                    setReceiving((q) => ({ ...q, [l.id]: parseQty(e.target.value) }))
                  }
                />
              ) : (
                (l.quantityReceived ?? "—")
              ),
          },
          {
            key: "unitPrice",
            header: "P.U.",
            align: "right",
            render: (l) => <MoneyDisplay amount={Math.round(l.unitPrice)} />,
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
        <span>
          <strong>Total</strong>
        </span>
        <strong>
          <MoneyDisplay amount={purchase.totalAmount} />
        </strong>
      </div>

      {paying && (
        <PayModal
          purchase={purchase}
          onClose={() => setPaying(false)}
          onDone={() => done("Paiement enregistré.")}
        />
      )}
      {cancelling && (
        <CancelModal
          purchase={purchase}
          onClose={() => setCancelling(false)}
          onDone={() => done("Achat annulé.")}
        />
      )}
    </section>
  );
}

function PayModal({
  purchase,
  onClose,
  onDone,
}: {
  purchase: Purchase;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const coffres = useQuery({ queryKey: ["coffres"], queryFn: () => pos.coffres() });
  const pay = useMutation({
    mutationFn: (body: { amount: number; coffreId: number; mode?: PaymentMode }) =>
      purchases.pay(purchase.id, body),
    onSuccess: () => {
      onDone();
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function submit(v: FormValues) {
    pay.mutate({
      amount: Number(v.amount ?? 0),
      coffreId: Number(v.coffreId),
      mode: v.mode ? (String(v.mode) as PaymentMode) : undefined,
    });
  }

  return (
    <Modal
      title={`Payer — ${purchase.reference ?? `Achat #${purchase.id}`}`}
      open
      onClose={onClose}
    >
      <p className="muted">
        Total de l'achat : <MoneyDisplay amount={purchase.totalAmount} />. Le reste à payer (et la
        garde de solde du coffre) sont vérifiés par le serveur (RG-A6/C5).
      </p>
      <CrudForm
        fields={[
          { name: "amount", label: "Montant à payer (Ar)", type: "money", required: true },
          {
            name: "coffreId",
            label: "Coffre",
            type: "select",
            required: true,
            options: (coffres.data?.results ?? []).map((c) => ({ value: c.id, label: c.name })),
          },
          {
            name: "mode",
            label: "Moyen",
            type: "select",
            options: [
              { value: "CASH", label: "Espèces" },
              { value: "MOBILE_MONEY", label: "Mobile money" },
              { value: "BANK", label: "Banque" },
            ],
          },
        ]}
        initial={{ amount: purchase.totalAmount, mode: "CASH" }}
        submitting={pay.isPending}
        submitLabel="Payer"
        onSubmit={submit}
        onCancel={onClose}
      />
    </Modal>
  );
}

function CancelModal({
  purchase,
  onClose,
  onDone,
}: {
  purchase: Purchase;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: (v: FormValues) =>
      purchases.cancel(purchase.id, { reason: String(v.reason ?? "") }),
    onSuccess: () => {
      onDone();
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal title="Annuler l'achat" open onClose={onClose}>
      <p className="muted">
        Possible tant que l'achat n'est pas réceptionné (RG-A5). Motif obligatoire.
      </p>
      <CrudForm
        fields={[{ name: "reason", label: "Motif", type: "text", required: true }]}
        submitting={cancel.isPending}
        submitLabel="Confirmer l'annulation"
        onSubmit={(v) => cancel.mutate(v)}
        onCancel={onClose}
      />
    </Modal>
  );
}
