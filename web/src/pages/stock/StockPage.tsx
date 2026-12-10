import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { CrudForm, type FieldSpec, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { useList } from "@/lib/hooks";
import { errorMessage } from "@/lib/errors";
import { MOVEMENT_LABEL, type StockMovement, type StockRow, stock } from "@/lib/stock";
import { products, storages } from "@/lib/resources";
import { useToast } from "@/lib/toast";

type Op = "adjust" | "opening";

/** Stock courant valorisé (CMUP) + mouvements (ledger) + ajustement / ouverture. Le transfert a
 *  son propre écran de saisie (/transfers/new). */
export function StockPage() {
  const navigate = useNavigate();
  const privileges = usePrivileges();
  const canWrite = can(privileges, "stock.adjust");
  const canTransfer = can(privileges, "transfer.send");
  const canRead = can(privileges, "stock.view");

  const [tab, setTab] = useState<"stock" | "movements">("stock");
  // Filtre « sous le seuil » porté par l'URL (`/stock?low=1`) : cible des alertes stock bas.
  const [params, setParams] = useSearchParams();
  const lowOnly = params.get("low") === "1";
  const setLowOnly = (on: boolean) =>
    setParams(
      (p) => {
        if (on) p.set("low", "1");
        else p.delete("low");
        return p;
      },
      { replace: true },
    );
  const [op, setOp] = useState<Op | null>(null);

  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const storageName = (id: number) =>
    storageList.data?.results.find((s) => s.id === id)?.name ?? `#${id}`;
  const productName = (id: number) =>
    productList.data?.results.find((p) => p.id === id)?.name ?? `#${id}`;

  const report = useQuery({
    queryKey: ["stock-report"],
    queryFn: () => stock.report(),
    enabled: canRead,
  });
  const movements = useQuery({
    queryKey: ["stock-movements"],
    queryFn: () => stock.movements(),
    enabled: tab === "movements",
  });

  const belowSet = new Set(
    (report.data?.belowThreshold ?? []).map((b) => `${b.storageId}:${b.productId}`),
  );
  const minStockOf = new Map(
    (report.data?.belowThreshold ?? []).map((b) => [`${b.storageId}:${b.productId}`, b.minStock]),
  );
  const stockRows = (report.data?.results ?? []).filter(
    (r) => !lowOnly || belowSet.has(`${r.storageId}:${r.productId}`),
  );

  return (
    <section>
      <div className="page-header">
        <h1>Stock</h1>
        <div className="row-inline">
          {canWrite && <button className="btn-secondary" onClick={() => setOp("adjust")}>Ajuster</button>}
          {canTransfer && (
            <button className="btn-secondary" onClick={() => navigate("/transfers/new")}>Transférer</button>
          )}
          {canWrite && <button className="btn-secondary" onClick={() => setOp("opening")}>Stock d'ouverture</button>}
        </div>
      </div>

      {!canRead && <p className="muted">Accès au stock réservé au magasinier, gérant ou propriétaire.</p>}

      {canRead && (
        <>
          <div className="tabs">
            <button className={tab === "stock" ? "tab active" : "tab"} onClick={() => setTab("stock")}>
              Stock valorisé
            </button>
            <button className={tab === "movements" ? "tab active" : "tab"} onClick={() => setTab("movements")}>
              Mouvements
            </button>
          </div>

          {tab === "stock" ? (
            <>
              {report.data && (
                <div className="tiles">
                  <div className="tile">
                    <div className="tile-label">Valorisation totale (CMUP)</div>
                    <div className="tile-value"><strong><MoneyDisplay amount={report.data.totalValuation} /></strong></div>
                  </div>
                  <div
                    className="tile tile-clickable"
                    role="button"
                    tabIndex={0}
                    title="Afficher uniquement les produits sous le seuil"
                    onClick={() => setLowOnly(true)}
                    onKeyDown={(e) => e.key === "Enter" && setLowOnly(true)}
                  >
                    <div className="tile-label">Produits sous le seuil</div>
                    <div className={`tile-value${report.data.belowThreshold.length ? " field-error" : ""}`}>
                      {report.data.belowThreshold.length}
                    </div>
                  </div>
                </div>
              )}
              <label className="field field-inline">
                <input type="checkbox" checked={lowOnly} onChange={(e) => setLowOnly(e.target.checked)} />
                <span>Sous le seuil uniquement</span>
              </label>
              <DataTable<StockRow>
                rows={report.data ? stockRows : undefined}
                isLoading={report.isLoading}
                error={report.error}
                emptyLabel={lowOnly ? "Aucun produit sous le seuil." : "Aucun stock."}
                rowKey={(r) => `${r.storageId}:${r.productId}`}
                columns={[
                  { key: "storage", header: "Dépôt", render: (r) => storageName(r.storageId) },
                  {
                    key: "product",
                    header: "Produit",
                    render: (r) => (
                      <>
                        {productName(r.productId)}
                        {belowSet.has(`${r.storageId}:${r.productId}`) && (
                          <span
                            className="badge badge-low"
                            title={`Sous le seuil (min. ${minStockOf.get(`${r.storageId}:${r.productId}`) ?? "?"})`}
                          >
                            seuil
                          </span>
                        )}
                      </>
                    ),
                  },
                  { key: "quantity", header: "Quantité", align: "right" },
                  { key: "avgCost", header: "CMUP", align: "right", render: (r) => <MoneyDisplay amount={Math.round(r.avgCost)} /> },
                  { key: "valuation", header: "Valorisation", align: "right", render: (r) => <MoneyDisplay amount={r.valuation ?? 0} /> },
                ]}
              />
            </>
          ) : (
            <DataTable<StockMovement>
              rows={movements.data?.results}
              isLoading={movements.isLoading}
              error={movements.error}
              emptyLabel="Aucun mouvement."
              columns={[
                { key: "movementDate", header: "Date", render: (m) => m.movementDate ?? "—" },
                { key: "type", header: "Type", render: (m) => MOVEMENT_LABEL[m.type] ?? m.type },
                { key: "product", header: "Produit", render: (m) => productName(m.product) },
                { key: "storage", header: "Dépôt", render: (m) => storageName(m.storage) },
                { key: "quantity", header: "Quantité", align: "right" },
                { key: "unitCost", header: "Coût unit.", align: "right", render: (m) => (m.unitCost != null ? <MoneyDisplay amount={Math.round(m.unitCost)} /> : "—") },
                { key: "sourceType", header: "Origine", render: (m) => m.sourceType ?? "—" },
              ]}
            />
          )}
        </>
      )}

      {op && (
        <StockOpDialog
          op={op}
          storageOptions={(storageList.data?.results ?? []).map((s) => ({ value: s.id, label: `${s.code} — ${s.name}` }))}
          productOptions={(productList.data?.results ?? []).map((p) => ({ value: p.id, label: p.name }))}
          onClose={() => setOp(null)}
        />
      )}
    </section>
  );
}

function StockOpDialog({
  op,
  storageOptions,
  productOptions,
  onClose,
}: {
  op: Op;
  storageOptions: { value: number; label: string }[];
  productOptions: { value: number; label: string }[];
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();

  const run = useMutation({
    mutationFn: (v: FormValues) => {
      if (op === "adjust") {
        return stock.adjust({
          storageId: Number(v.storageId),
          productId: Number(v.productId),
          direction: String(v.direction) as "IN" | "OUT",
          quantity: Number(v.quantity),
          note: String(v.note ?? ""),
        });
      }
      return stock.opening({
        storageId: Number(v.storageId),
        productId: Number(v.productId),
        quantity: Number(v.quantity),
        unitCost: Number(v.unitCost),
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["stock-report"] });
      void qc.invalidateQueries({ queryKey: ["stock-movements"] });
      toast.success("Opération enregistrée.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const title = op === "adjust" ? "Ajustement de stock" : "Stock d'ouverture";

  const fields: FieldSpec[] =
    op === "adjust"
      ? [
          { name: "storageId", label: "Dépôt", type: "select", required: true, options: storageOptions },
          { name: "productId", label: "Produit", type: "select", required: true, options: productOptions },
          {
            name: "direction",
            label: "Sens",
            type: "select",
            required: true,
            options: [
              { value: "IN", label: "Entrée (+)" },
              { value: "OUT", label: "Sortie (−)" },
            ],
          },
          { name: "quantity", label: "Quantité", type: "quantity", required: true },
          { name: "note", label: "Motif", type: "text", required: true, help: "Obligatoire (RG-S7)." },
        ]
      : [
          { name: "storageId", label: "Dépôt", type: "select", required: true, options: storageOptions },
          { name: "productId", label: "Produit", type: "select", required: true, options: productOptions },
          { name: "quantity", label: "Quantité", type: "quantity", required: true },
          { name: "unitCost", label: "Coût unitaire", type: "quantity", required: true },
        ];

  return (
    <Modal title={title} open onClose={onClose}>
      <CrudForm
        fields={fields}
        submitting={run.isPending}
        submitLabel="Enregistrer"
        onSubmit={(v) => run.mutate(v)}
        onCancel={onClose}
      />
    </Modal>
  );
}
