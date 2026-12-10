import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { CrudForm, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { DocSteps } from "@/components/DocSteps";
import { ErrorBanner } from "@/components/ErrorBanner";
import { Modal } from "@/components/Modal";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { products, storages } from "@/lib/resources";
import { type Replenishment, replenishments, transfers } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { parseQty, useStockMap } from "./stockInput";

/** Détail d'une demande de réappro (§13.3) : parcours brouillon → soumise → approuvée
 *  (quantités ajustables, RG-S8) → satisfaite (crée le transfert en préparation, RG-S10),
 *  ou rejetée.
 *  Chaque transition passe par son action dédiée ; le serveur tranche. */
export function ReplenishmentDetailPage() {
  const { id } = useParams();
  const reqId = Number(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const canRequest = can(privileges, "replenishment.request");
  const canApprove = can(privileges, "replenishment.approve");

  const query = useQuery({
    queryKey: ["replenishments", reqId],
    queryFn: () => replenishments.get(reqId),
  });
  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const storageName = (sid: number) =>
    storageList.data?.results.find((s) => s.id === sid)?.name ?? `#${sid}`;
  const productName = (pid: number) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? `#${pid}`;

  const req = query.data;
  const supplierStock = useStockMap(req?.supplierStorage);
  const requesterStock = useStockMap(req?.requesterStorage);

  // Approbation en place : les quantités approuvées se saisissent directement dans le tableau.
  const [approving, setApproving] = useState<Record<number, number> | null>(null);
  const [rejecting, setRejecting] = useState(false);

  function done(msg: string) {
    void qc.invalidateQueries({ queryKey: ["replenishments"] });
    void qc.invalidateQueries({ queryKey: ["stocks"] });
    void qc.invalidateQueries({ queryKey: ["stock-report"] });
    toast.success(msg);
  }
  const submit = useMutation({
    mutationFn: () => replenishments.submit(reqId),
    onSuccess: () => done("Demande soumise."),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const approve = useMutation({
    mutationFn: (qty: Record<number, number>) => replenishments.approve(reqId, qty),
    onSuccess: () => {
      setApproving(null);
      done("Demande approuvée.");
    },
  });
  const fulfill = useMutation({
    mutationFn: () => replenishments.fulfill(reqId),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["transfers"] });
      done("Transfert créé (en préparation) : il reste à l'envoyer.");
      navigate(`/transfers/${res.transferId}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  // Transfert issu de cette demande (le plus récent non annulé), pour suivre l'acheminement.
  const transferList = useQuery({
    queryKey: ["transfers"],
    queryFn: () => transfers.list(),
    enabled: req?.status === "FULFILLED",
  });
  const linked = (transferList.data?.results ?? []).find(
    (t) => t.replenishmentRequest === reqId && t.status !== "CANCELLED",
  );

  if (query.error) return <ErrorBanner error={query.error} />;
  if (!req) return <p>Chargement…</p>;

  const stockOf = (map: Map<number, number>, pid: number) => map.get(pid) ?? "—";
  const startApproval = () =>
    setApproving(
      Object.fromEntries(
        req.lines.map((l) => {
          const available = supplierStock.map.get(l.product);
          // Pré-remplir avec la demande, plafonnée au disponible connu (RG-S8).
          const q =
            available === undefined
              ? l.quantityRequested
              : Math.min(l.quantityRequested, Math.max(0, available));
          return [l.id, q];
        }),
      ),
    );

  return (
    <section>
      <div className="page-header">
        <h1>
          Réappro {req.reference ?? `brouillon #${req.id}`} <StatusBadge status={req.status} />
        </h1>
        <button className="btn-secondary" onClick={() => navigate("/replenishments")}>
          ← Réapprovisionnements
        </button>
      </div>

      <dl className="doc-meta">
        <div>
          <dt>Date</dt>
          <dd>{req.requestDate}</dd>
        </div>
        <div>
          <dt>Demandeur (reçoit)</dt>
          <dd>{storageName(req.requesterStorage)}</dd>
        </div>
        <div>
          <dt>Fournisseur (expédie)</dt>
          <dd>{storageName(req.supplierStorage)}</dd>
        </div>
        {req.note && (
          <div>
            <dt>Note</dt>
            <dd>{req.note}</dd>
          </div>
        )}
        {linked && (
          <div>
            <dt>Transfert</dt>
            <dd>
              <Link to={`/transfers/${linked.id}`}>
                {linked.reference ?? `en préparation #${linked.id}`}
              </Link>{" "}
              <StatusBadge status={linked.status} />
            </dd>
          </div>
        )}
      </dl>

      <DocSteps steps={STEPS} status={req.status} />

      {approving === null ? (
        <div className="doc-actions">
          {req.status === "DRAFT" && canRequest && (
            <button onClick={() => submit.mutate()} disabled={submit.isPending}>
              Soumettre
            </button>
          )}
          {req.status === "REQUESTED" && canApprove && (
            <>
              <button onClick={startApproval}>Approuver</button>
              <button className="btn-secondary btn-danger" onClick={() => setRejecting(true)}>
                Rejeter
              </button>
            </>
          )}
          {req.status === "APPROVED" && canRequest && (
            <button onClick={() => fulfill.mutate()} disabled={fulfill.isPending}>
              Satisfaire (créer le transfert)
            </button>
          )}
        </div>
      ) : (
        <div className="doc-actions">
          <span className="muted">Ajustez les quantités approuvées puis confirmez.</span>
          <button onClick={() => approve.mutate(approving)} disabled={approve.isPending}>
            {approve.isPending ? "Approbation…" : "Confirmer l'approbation"}
          </button>
          <button
            className="btn-secondary"
            onClick={() => setApproving(null)}
            disabled={approve.isPending}
          >
            Annuler
          </button>
        </div>
      )}
      <ErrorBanner error={approve.error} />

      <DataTable<Replenishment["lines"][number]>
        rows={req.lines}
        emptyLabel="Aucune ligne."
        columns={[
          { key: "product", header: "Produit", render: (l) => productName(l.product) },
          {
            key: "requesterStock",
            header: "Stock demandeur",
            align: "right",
            render: (l) => stockOf(requesterStock.map, l.product),
          },
          {
            key: "supplierStock",
            header: "Dispo fournisseur",
            align: "right",
            render: (l) => stockOf(supplierStock.map, l.product),
          },
          { key: "quantityRequested", header: "Demandé", align: "right" },
          {
            key: "quantityApproved",
            header: "Approuvé",
            align: "right",
            render: (l) =>
              approving ? (
                <input
                  type="text"
                  inputMode="decimal"
                  className="input-qty"
                  aria-label={`Approuvé — ${productName(l.product)}`}
                  value={approving[l.id] ?? ""}
                  onChange={(e) =>
                    setApproving((q) => ({ ...q, [l.id]: parseQty(e.target.value) }))
                  }
                />
              ) : (
                (l.quantityApproved ?? "—")
              ),
          },
        ]}
      />

      {rejecting && (
        <RejectModal
          req={req}
          onClose={() => setRejecting(false)}
          onDone={() => done("Demande rejetée.")}
        />
      )}
    </section>
  );
}

const STEPS = [
  { status: "DRAFT", label: "Brouillon" },
  { status: "REQUESTED", label: "Soumise" },
  { status: "APPROVED", label: "Approuvée" },
  { status: "FULFILLED", label: "Satisfaite" },
];

function RejectModal({
  req,
  onClose,
  onDone,
}: {
  req: Replenishment;
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const reject = useMutation({
    mutationFn: (v: FormValues) => replenishments.reject(req.id, String(v.reason ?? "")),
    onSuccess: () => {
      onDone();
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal title="Rejeter la demande" open onClose={onClose}>
      <CrudForm
        fields={[{ name: "reason", label: "Motif du rejet", type: "text" }]}
        submitting={reject.isPending}
        submitLabel="Rejeter"
        onSubmit={(v) => reject.mutate(v)}
        onCancel={onClose}
      />
    </Modal>
  );
}
