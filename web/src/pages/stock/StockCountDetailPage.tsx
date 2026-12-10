import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DataTable } from "@/components/DataTable";
import { ErrorBanner } from "@/components/ErrorBanner";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { products, storages } from "@/lib/resources";
import { type StockCountLine, stockCounts } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { useStockMap } from "./stockInput";

/** Détail d'un inventaire (§13.3, RG-S6). En brouillon, le théorique affiché est le stock
 *  courant (indicatif) ; à la validation le serveur fige théorique et écart et génère les
 *  ajustements. Annulation = statut, rien n'est supprimé. */
export function StockCountDetailPage() {
  const { id } = useParams();
  const countId = Number(id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const canManage = can(privileges, "stock_count.manage");
  const canValidate = can(privileges, "stock_count.validate");

  const query = useQuery({
    queryKey: ["stock-counts", countId],
    queryFn: () => stockCounts.get(countId),
  });
  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const productName = (pid: number) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? `#${pid}`;
  const count = query.data;
  const isDraft = count?.status === "DRAFT";
  const current = useStockMap(isDraft ? count?.storage : null);
  const [cancelling, setCancelling] = useState(false);

  function done(msg: string) {
    void qc.invalidateQueries({ queryKey: ["stock-counts"] });
    void qc.invalidateQueries({ queryKey: ["stocks"] });
    void qc.invalidateQueries({ queryKey: ["stock-report"] });
    toast.success(msg);
  }
  const validate = useMutation({
    mutationFn: () => stockCounts.validate(countId),
    onSuccess: () => done("Inventaire validé (ajustements appliqués)."),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const cancel = useMutation({
    mutationFn: () => stockCounts.cancel(countId),
    onSuccess: () => {
      setCancelling(false);
      done("Inventaire annulé.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (query.error) return <ErrorBanner error={query.error} />;
  if (!count) return <p>Chargement…</p>;

  const storageName =
    storageList.data?.results.find((s) => s.id === count.storage)?.name ?? `#${count.storage}`;
  const theoreticalOf = (l: StockCountLine) =>
    isDraft ? (current.map.get(l.product) ?? 0) : l.theoreticalQty;
  const diffOf = (l: StockCountLine) => {
    if (!isDraft) return l.difference;
    return l.countedQty - (current.map.get(l.product) ?? 0);
  };
  const gaps = count.lines.filter((l) => (diffOf(l) ?? 0) !== 0).length;

  return (
    <section>
      <div className="page-header">
        <h1>
          Inventaire {count.reference ?? `brouillon #${count.id}`}{" "}
          <StatusBadge status={count.status} />
        </h1>
        <button className="btn-secondary" onClick={() => navigate("/stock-counts")}>
          ← Inventaires
        </button>
      </div>

      <dl className="doc-meta">
        <div>
          <dt>Date</dt>
          <dd>{count.countDate}</dd>
        </div>
        <div>
          <dt>Dépôt</dt>
          <dd>{storageName}</dd>
        </div>
        <div>
          <dt>Produits</dt>
          <dd>{count.lines.length}</dd>
        </div>
        <div>
          <dt>{isDraft ? "Écarts estimés" : "Écarts"}</dt>
          <dd>{count.status === "CANCELLED" ? "—" : gaps}</dd>
        </div>
        {count.note && (
          <div>
            <dt>Note</dt>
            <dd>{count.note}</dd>
          </div>
        )}
      </dl>

      {isDraft && (
        <div className="doc-actions">
          {canValidate && (
            <button onClick={() => validate.mutate()} disabled={validate.isPending}>
              {validate.isPending ? "Validation…" : "Valider l'inventaire"}
            </button>
          )}
          {canManage && (
            <button className="btn-secondary btn-danger" onClick={() => setCancelling(true)}>
              Annuler l'inventaire
            </button>
          )}
        </div>
      )}
      {isDraft && (
        <p className="field-help">
          Théorique = stock actuel du dépôt (indicatif). Il sera figé, avec l'écart, à la validation
          (RG-S6).
        </p>
      )}

      <DataTable<StockCountLine>
        rows={count.lines}
        emptyLabel="Aucune ligne."
        columns={[
          { key: "product", header: "Produit", render: (l) => productName(l.product) },
          {
            key: "theoreticalQty",
            header: "Théorique",
            align: "right",
            render: (l) => theoreticalOf(l) ?? "—",
          },
          { key: "countedQty", header: "Compté", align: "right" },
          {
            key: "difference",
            header: "Écart",
            align: "right",
            render: (l) => {
              const d = diffOf(l);
              if (d == null) return "—";
              return (
                <span className={d === 0 ? undefined : "field-error"}>{d > 0 ? `+${d}` : d}</span>
              );
            },
          },
        ]}
      />

      {cancelling && (
        <ConfirmDialog
          title="Annuler l'inventaire"
          confirmLabel="Annuler l'inventaire"
          danger
          pending={cancel.isPending}
          onConfirm={() => cancel.mutate()}
          onClose={() => setCancelling(false)}
        >
          <p>
            Le comptage est conservé avec le statut « annulé » ; aucun ajustement de stock ne sera
            appliqué.
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}
