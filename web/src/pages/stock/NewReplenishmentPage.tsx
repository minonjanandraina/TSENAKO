import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ErrorBanner } from "@/components/ErrorBanner";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { products, storages } from "@/lib/resources";
import { type Replenishment, replenishments } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { ProductCatalog } from "./ProductCatalog";
import { parseQty, useStockMap } from "./stockInput";

interface Line {
  productId: number;
  name: string;
  quantityRequested: number;
}

/** Saisie d'une demande de réappro (§13.3), sur le modèle de l'écran de vente : catalogue à
 *  gauche (avec le stock des deux dépôts, à titre indicatif), demande à droite. Enregistre un
 *  brouillon, ou l'enregistre et le soumet d'un coup ; on ouvre ensuite le détail. */
export function NewReplenishmentPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();

  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const [requesterId, setRequester] = useState<number | "">("");
  const [supplierId, setSupplier] = useState<number | "">("");
  const [lines, setLines] = useState<Line[]>([]);

  const requesterStock = useStockMap(requesterId);
  const supplierStock = useStockMap(supplierId);
  const productName = (pid: number, fallback: string) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? (fallback || `#${pid}`);

  const save = useMutation({
    mutationFn: async (
      andSubmit: boolean,
    ): Promise<{ req: Replenishment; submitError?: unknown }> => {
      const created = await replenishments.create({
        requesterStorageId: Number(requesterId),
        supplierStorageId: Number(supplierId),
        lines: lines.map((l) => ({
          productId: l.productId,
          quantityRequested: l.quantityRequested,
        })),
      });
      if (!andSubmit) return { req: created };
      // Le brouillon existe déjà : un échec de soumission ne doit pas faire perdre la saisie.
      try {
        return { req: await replenishments.submit(created.id) };
      } catch (submitError) {
        return { req: created, submitError };
      }
    },
    onSuccess: ({ req, submitError }, andSubmit) => {
      void qc.invalidateQueries({ queryKey: ["replenishments"] });
      if (submitError)
        toast.error(`Brouillon créé, mais non soumis : ${errorMessage(submitError)}`);
      else toast.success(andSubmit ? "Demande créée et soumise." : "Demande créée (brouillon).");
      navigate(`/replenishments/${req.id}`);
    },
  });

  function addProduct(productId: number, name: string) {
    setLines((ls) =>
      ls.some((l) => l.productId === productId)
        ? ls.map((l) =>
            l.productId === productId ? { ...l, quantityRequested: l.quantityRequested + 1 } : l,
          )
        : [...ls, { productId, name, quantityRequested: 1 }],
    );
  }

  function submit(andSubmit: boolean) {
    if (!requesterId || !supplierId)
      return toast.error("Dépôts demandeur et fournisseur obligatoires.");
    if (requesterId === supplierId) return toast.error("Les deux dépôts doivent être différents.");
    if (lines.length === 0) return toast.error("Ajoutez au moins un produit.");
    if (lines.some((l) => l.quantityRequested <= 0))
      return toast.error("Quantités strictement positives.");
    save.mutate(andSubmit);
  }

  const qtyLabel = (map: Map<number, number>, pid: number) => {
    const q = map.get(pid);
    return q === undefined ? "—" : q;
  };
  const storageOptions = (storageList.data?.results ?? []).map((s) => (
    <option key={s.id} value={s.id}>
      {s.code} — {s.name}
    </option>
  ));

  return (
    <section className="pos">
      <div className="page-header">
        <h1>Nouvelle demande de réappro</h1>
        <button className="btn-secondary" onClick={() => navigate("/replenishments")}>
          ← Réapprovisionnements
        </button>
      </div>

      <ErrorBanner error={save.error} />

      <div className="pos-grid">
        <ProductCatalog
          onPick={addProduct}
          selected={(pid) => lines.some((l) => l.productId === pid)}
          hint={supplierId ? (pid) => <>dispo : {qtyLabel(supplierStock.map, pid)}</> : undefined}
        />

        <div className="pos-cart">
          <h2>Demande</h2>
          <div className="pos-options">
            <label className="field">
              <span className="field-label">
                Dépôt demandeur (reçoit)<span className="req"> *</span>
              </span>
              <select
                value={requesterId}
                onChange={(e) => setRequester(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {storageOptions}
              </select>
            </label>
            <label className="field">
              <span className="field-label">
                Dépôt fournisseur (expédie)<span className="req"> *</span>
              </span>
              <select
                value={supplierId}
                onChange={(e) => setSupplier(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {storageOptions}
              </select>
            </label>
          </div>

          {lines.length === 0 && (
            <p className="muted">Cliquez sur un produit du catalogue pour l'ajouter.</p>
          )}
          {lines.map((l) => {
            const name = productName(l.productId, l.name);
            const available = supplierStock.map.get(l.productId);
            const over =
              supplierId !== "" && available !== undefined && l.quantityRequested > available;
            return (
              <div key={l.productId} className="cart-line doc-line">
                <div className="cart-line-name">
                  {name}
                  <div className="field-help">
                    Ici : {qtyLabel(requesterStock.map, l.productId)} · Fournisseur :{" "}
                    {qtyLabel(supplierStock.map, l.productId)}
                  </div>
                </div>
                <label className="cart-field">
                  Demandé
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={`Demandé — ${name}`}
                    className={over ? "input-warn" : undefined}
                    value={l.quantityRequested}
                    onChange={(e) =>
                      setLines((ls) =>
                        ls.map((x) =>
                          x.productId === l.productId
                            ? { ...x, quantityRequested: parseQty(e.target.value) }
                            : x,
                        ),
                      )
                    }
                  />
                </label>
                <button
                  className="btn-link btn-danger"
                  aria-label={`Retirer ${name}`}
                  onClick={() => setLines((ls) => ls.filter((x) => x.productId !== l.productId))}
                >
                  ×
                </button>
              </div>
            );
          })}
          <p className="field-help">
            Le stock affiché est indicatif ; l'approbation est plafonnée au disponible du dépôt
            fournisseur (RG-S8, vérifié serveur).
          </p>

          <button
            className="pos-submit"
            onClick={() => submit(true)}
            disabled={save.isPending || lines.length === 0}
          >
            {save.isPending ? "Enregistrement…" : "Créer et soumettre"}
          </button>
          <button
            className="btn-secondary pos-submit-alt"
            onClick={() => submit(false)}
            disabled={save.isPending || lines.length === 0}
          >
            Enregistrer en brouillon
          </button>
        </div>
      </div>
    </section>
  );
}
