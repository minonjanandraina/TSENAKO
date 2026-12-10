import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { ErrorBanner } from "@/components/ErrorBanner";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { products, storages } from "@/lib/resources";
import { type StockCount, stockCounts } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { ProductCatalog } from "./ProductCatalog";
import { parseQty, useStockMap } from "./stockInput";

interface CountLine {
  productId: number;
  name: string;
  countedQty: number | "";
}

/** Saisie d'un inventaire (§13.3, RG-S6), sur le modèle de l'écran de vente : on choisit le
 *  dépôt, on ajoute les produits depuis le catalogue (ou tout le stock du dépôt d'un clic) et on
 *  saisit les quantités comptées. Le théorique et l'écart affichés sont **indicatifs** : le
 *  serveur les fige à la validation. */
export function NewStockCountPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const canValidate = can(usePrivileges(), "stock_count.validate");

  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const [storageId, setStorageId] = useState<number | "">("");
  const [lines, setLines] = useState<CountLine[]>([]);
  const theoretical = useStockMap(storageId);
  const productName = (pid: number, fallback: string) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? (fallback || `#${pid}`);

  const save = useMutation({
    mutationFn: async (
      andValidate: boolean,
    ): Promise<{ count: StockCount; validateError?: unknown }> => {
      const created = await stockCounts.create({
        storageId: Number(storageId),
        lines: lines.map((l) => ({ productId: l.productId, countedQty: Number(l.countedQty) })),
      });
      if (!andValidate) return { count: created };
      // Le brouillon existe déjà : un échec de validation ne doit pas faire perdre le comptage.
      try {
        return { count: await stockCounts.validate(created.id) };
      } catch (validateError) {
        return { count: created, validateError };
      }
    },
    onSuccess: ({ count, validateError }, andValidate) => {
      void qc.invalidateQueries({ queryKey: ["stock-counts"] });
      if (andValidate && !validateError) {
        void qc.invalidateQueries({ queryKey: ["stocks"] });
        void qc.invalidateQueries({ queryKey: ["stock-report"] });
      }
      if (validateError)
        toast.error(`Brouillon créé, mais non validé : ${errorMessage(validateError)}`);
      else
        toast.success(
          andValidate
            ? "Inventaire validé (ajustements appliqués)."
            : "Inventaire créé (brouillon).",
        );
      navigate(`/stock-counts/${count.id}`);
    },
  });

  function addProduct(productId: number, name: string) {
    setLines((ls) =>
      ls.some((l) => l.productId === productId) ? ls : [...ls, { productId, name, countedQty: "" }],
    );
  }

  /** Ajoute d'un coup tous les produits présents dans le stock du dépôt (inventaire complet). */
  function addAllInStock() {
    setLines((ls) => {
      const known = new Set(ls.map((l) => l.productId));
      const extra = [...theoretical.map.keys()]
        .filter((pid) => !known.has(pid))
        .map((pid) => ({ productId: pid, name: "", countedQty: "" as const }));
      return [...ls, ...extra];
    });
  }

  function submit(andValidate: boolean) {
    if (!storageId) return toast.error("Dépôt obligatoire.");
    if (lines.length === 0) return toast.error("Ajoutez au moins un produit.");
    if (lines.some((l) => l.countedQty === ""))
      return toast.error("Saisissez la quantité comptée de chaque produit.");
    save.mutate(andValidate);
  }

  const diffOf = (l: CountLine) => {
    const t = theoretical.map.get(l.productId) ?? 0;
    return l.countedQty === "" ? null : Number(l.countedQty) - t;
  };
  const counted = lines.filter((l) => l.countedQty !== "").length;
  const gaps = lines.filter((l) => (diffOf(l) ?? 0) !== 0).length;

  return (
    <section className="pos">
      <div className="page-header">
        <h1>Nouvel inventaire</h1>
        <button className="btn-secondary" onClick={() => navigate("/stock-counts")}>
          ← Inventaires
        </button>
      </div>

      <ErrorBanner error={save.error} />

      <div className="pos-grid">
        <ProductCatalog
          onPick={addProduct}
          selected={(pid) => lines.some((l) => l.productId === pid)}
          hint={storageId ? (pid) => <>stock : {theoretical.map.get(pid) ?? 0}</> : undefined}
          toolbar={
            <button
              type="button"
              className="btn-secondary"
              onClick={addAllInStock}
              disabled={!storageId || !theoretical.isFetched}
              title="Ajoute tous les produits en stock dans ce dépôt"
            >
              Tout le stock du dépôt
            </button>
          }
        />

        <div className="pos-cart">
          <h2>Comptage</h2>
          <div className="pos-options">
            <label className="field">
              <span className="field-label">
                Dépôt<span className="req"> *</span>
              </span>
              <select
                value={storageId}
                onChange={(e) => setStorageId(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {(storageList.data?.results ?? []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.code} — {s.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {lines.length === 0 && (
            <p className="muted">Cliquez sur un produit du catalogue pour l'ajouter.</p>
          )}
          {lines.map((l) => {
            const name = productName(l.productId, l.name);
            const diff = diffOf(l);
            return (
              <div key={l.productId} className="cart-line count-line">
                <div className="cart-line-name">
                  {name}
                  <div className="field-help">
                    Théorique : {theoretical.map.get(l.productId) ?? 0}
                  </div>
                </div>
                <label className="cart-field">
                  Compté
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={`Compté — ${name}`}
                    value={l.countedQty}
                    onChange={(e) =>
                      setLines((ls) =>
                        ls.map((x) =>
                          x.productId === l.productId
                            ? {
                                ...x,
                                countedQty:
                                  e.target.value.trim() === "" ? "" : parseQty(e.target.value),
                              }
                            : x,
                        ),
                      )
                    }
                  />
                </label>
                <span
                  className={diff ? "cart-line-amount field-error" : "cart-line-amount"}
                  title="Écart estimé"
                >
                  {diff === null ? "—" : diff > 0 ? `+${diff}` : diff}
                </span>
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

          {lines.length > 0 && (
            <div className="pos-total">
              <span>
                {counted}/{lines.length} compté(s)
              </span>
              <span>{gaps} écart(s)</span>
            </div>
          )}
          <p className="field-help">
            Le théorique et l'écart sont figés par le serveur à la validation (RG-S6).
          </p>

          {canValidate && (
            <button
              className="pos-submit"
              onClick={() => submit(true)}
              disabled={save.isPending || lines.length === 0}
            >
              {save.isPending ? "Enregistrement…" : "Enregistrer et valider"}
            </button>
          )}
          <button
            className={canValidate ? "btn-secondary pos-submit-alt" : "pos-submit"}
            onClick={() => submit(false)}
            disabled={save.isPending || lines.length === 0}
          >
            {!canValidate && save.isPending ? "Enregistrement…" : "Enregistrer en brouillon"}
          </button>
        </div>
      </div>
    </section>
  );
}
