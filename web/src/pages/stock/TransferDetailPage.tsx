import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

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
import { products, storages } from "@/lib/resources";
import { type Transfer, type TransferLine, transfers } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { parseQty, useStockMap } from "./stockInput";

const STEPS = [
  { status: "PREPARATION", label: "En préparation" },
  { status: "SENT", label: "Envoyé (en transit)" },
  { status: "RECEIVED", label: "Reçu" },
];

/** Détail d'un transfert (RG-S10) : préparation (modifiable) → envoi (sortie du dépôt source au
 *  CMUP) → réception en place (quantités reçues ≤ envoyées ; écart = perte en transit motivée).
 *  Annulation possible seulement avant l'envoi. */
export function TransferDetailPage() {
  const { id } = useParams();
  const transferId = Number(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const canSend = can(privileges, "transfer.send");
  const canReceive = can(privileges, "transfer.receive");

  const query = useQuery({
    queryKey: ["transfers", transferId],
    queryFn: () => transfers.get(transferId),
  });
  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const storageName = (sid: number) =>
    storageList.data?.results.find((s) => s.id === sid)?.name ?? `#${sid}`;
  const productName = (pid: number) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? `#${pid}`;

  const transfer = query.data;
  const sourceStock = useStockMap(
    transfer?.status === "PREPARATION" ? transfer.sourceStorage : null,
  );

  // Réception en place : quantités reçues saisies dans le tableau, motif si écart.
  const [receiving, setReceiving] = useState<Record<number, number> | null>(null);
  const [lossReason, setLossReason] = useState("");
  const [cancelling, setCancelling] = useState(false);

  function done(msg: string) {
    void qc.invalidateQueries({ queryKey: ["transfers"] });
    void qc.invalidateQueries({ queryKey: ["stocks"] });
    void qc.invalidateQueries({ queryKey: ["stock-report"] });
    void qc.invalidateQueries({ queryKey: ["replenishments"] });
    toast.success(msg);
  }
  const send = useMutation({
    mutationFn: () => transfers.send(transferId),
    onSuccess: () => done("Transfert envoyé (stock sorti du dépôt source)."),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const receive = useMutation({
    mutationFn: (qty: Record<number, number>) =>
      transfers.receive(transferId, {
        receivedQuantities: qty,
        lossReason: lossReason.trim() || undefined,
      }),
    onSuccess: () => {
      setReceiving(null);
      setLossReason("");
      done("Transfert réceptionné (stock entré à destination).");
    },
  });

  if (query.error) return <ErrorBanner error={query.error} />;
  if (!transfer) return <p>Chargement…</p>;

  const isPrep = transfer.status === "PREPARATION";
  const gapOf = (l: TransferLine) =>
    receiving
      ? l.quantitySent - (receiving[l.id] ?? l.quantitySent)
      : l.quantityReceived == null
        ? null
        : l.quantitySent - l.quantityReceived;
  const hasLoss = transfer.lines.some((l) => (gapOf(l) ?? 0) > 0);

  return (
    <section>
      <div className="page-header">
        <h1>
          Transfert {transfer.reference ?? `en préparation #${transfer.id}`}{" "}
          <StatusBadge status={transfer.status} />
        </h1>
        <button className="btn-secondary" onClick={() => navigate("/transfers")}>
          ← Transferts
        </button>
      </div>

      <dl className="doc-meta">
        <div>
          <dt>De (expédie)</dt>
          <dd>{storageName(transfer.sourceStorage)}</dd>
        </div>
        <div>
          <dt>Vers (reçoit)</dt>
          <dd>{storageName(transfer.destinationStorage)}</dd>
        </div>
        <div>
          <dt>Créé le</dt>
          <dd>{transfer.transferDate}</dd>
        </div>
        <div>
          <dt>Envoyé le</dt>
          <dd>{transfer.sentAt ? transfer.sentAt.slice(0, 10) : "—"}</dd>
        </div>
        <div>
          <dt>Reçu le</dt>
          <dd>{transfer.receivedAt ? transfer.receivedAt.slice(0, 10) : "—"}</dd>
        </div>
        {transfer.replenishmentRequest && (
          <div>
            <dt>Origine</dt>
            <dd>
              <Link to={`/replenishments/${transfer.replenishmentRequest}`}>
                Demande de réappro
              </Link>
            </dd>
          </div>
        )}
        {transfer.note && (
          <div>
            <dt>Note</dt>
            <dd className="pre-line">{transfer.note}</dd>
          </div>
        )}
      </dl>

      <DocSteps steps={STEPS} status={transfer.status} />

      {receiving === null ? (
        <div className="doc-actions">
          {isPrep && canSend && (
            <>
              <button onClick={() => send.mutate()} disabled={send.isPending}>
                {send.isPending ? "Envoi…" : "Envoyer"}
              </button>
              <button
                className="btn-secondary"
                onClick={() => navigate(`/transfers/${transfer.id}/edit`)}
              >
                Modifier
              </button>
              <button className="btn-secondary btn-danger" onClick={() => setCancelling(true)}>
                Annuler le transfert
              </button>
            </>
          )}
          {transfer.status === "SENT" && canReceive && (
            <button
              onClick={() =>
                setReceiving(Object.fromEntries(transfer.lines.map((l) => [l.id, l.quantitySent])))
              }
            >
              Réceptionner
            </button>
          )}
        </div>
      ) : (
        <div className="doc-actions">
          <span className="muted">
            Saisissez les quantités reçues (≤ envoyé). Un écart est une perte en transit.
          </span>
          {hasLoss && (
            <label className="field field-inline">
              <span className="field-label">
                Motif de la perte<span className="req"> *</span>
              </span>
              <input
                type="text"
                value={lossReason}
                onChange={(e) => setLossReason(e.target.value)}
                placeholder="ex. casse"
              />
            </label>
          )}
          <button
            onClick={() => receive.mutate(receiving)}
            disabled={receive.isPending || (hasLoss && !lossReason.trim())}
          >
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

      <DataTable<TransferLine>
        rows={transfer.lines}
        emptyLabel="Aucune ligne."
        columns={[
          { key: "product", header: "Produit", render: (l) => productName(l.product) },
          ...(isPrep
            ? [
                {
                  key: "available",
                  header: "Dispo source",
                  align: "right" as const,
                  render: (l: TransferLine) => {
                    const a = sourceStock.map.get(l.product) ?? 0;
                    return (
                      <span className={l.quantitySent > a ? "field-error" : undefined}>{a}</span>
                    );
                  },
                },
              ]
            : []),
          { key: "quantitySent", header: "Envoyé", align: "right" },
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
            key: "gap",
            header: "Perte",
            align: "right",
            render: (l) => {
              const g = gapOf(l);
              if (g == null) return "—";
              return <span className={g > 0 ? "field-error" : undefined}>{g > 0 ? g : 0}</span>;
            },
          },
          {
            key: "unitCost",
            header: "Coût unit. (CMUP)",
            align: "right",
            render: (l) =>
              l.unitCost != null ? <MoneyDisplay amount={Math.round(l.unitCost)} /> : "—",
          },
        ]}
      />

      {cancelling && (
        <CancelModal
          transfer={transfer}
          onClose={() => setCancelling(false)}
          onDone={() => done("Transfert annulé.")}
        />
      )}
    </section>
  );
}

function CancelModal({
  transfer,
  onClose,
  onDone,
}: {
  transfer: Transfer;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const cancel = useMutation({
    mutationFn: (v: FormValues) => transfers.cancel(transfer.id, String(v.reason ?? "")),
    onSuccess: () => {
      onDone();
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal title="Annuler le transfert" open onClose={onClose}>
      <p className="muted">
        Rien n'a encore bougé : le transfert est conservé avec le statut « annulé ».
        {transfer.replenishmentRequest
          ? " La demande de réappro d'origine redevient à satisfaire."
          : ""}
      </p>
      <CrudForm
        fields={[{ name: "reason", label: "Motif", type: "text" }]}
        submitting={cancel.isPending}
        submitLabel="Confirmer l'annulation"
        onSubmit={(v) => cancel.mutate(v)}
        onCancel={onClose}
      />
    </Modal>
  );
}
