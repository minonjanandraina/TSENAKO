import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ErrorBanner } from "@/components/ErrorBanner";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { useList } from "@/lib/hooks";
import { estimateLine } from "@/lib/money";
import { currentPriceOf } from "@/lib/prices";
import { type CreatePurchaseInput, purchases } from "@/lib/purchases";
import { productParameters, products, storages, suppliers } from "@/lib/resources";
import { useToast } from "@/lib/toast";
import { ProductCatalog } from "@/pages/stock/ProductCatalog";
import { parseQty, useStockMap } from "@/pages/stock/stockInput";

interface LineDraft {
  productId: number;
  name: string;
  quantityOrdered: number;
  /** Saisie brute du prix (décimales permises : un prix d'achat est un double, RG-M7). */
  priceText: string;
  /** D'où vient le prix pré-rempli (affiché sous la ligne tant qu'il n'est pas modifié). */
  priceSource: "reference" | "cmup" | "manual";
}

/** Prix d'achat unitaire saisi : espaces ignorés, virgule décimale acceptée. */
function parsePrice(text: string): number {
  const n = Number(text.replace(/[\s\u00a0\u202f]/g, "").replace(",", "."));
  return Number.isFinite(n) && n > 0 ? n : 0;
}

/** Prix pré-rempli lisible : au plus 2 décimales, sans zéros inutiles (833,33 ; 1500). */
function priceToText(n: number): string {
  return String(Math.round(n * 100) / 100).replace(".", ",");
}

const SOURCE_LABEL: Record<LineDraft["priceSource"], string> = {
  reference: "prix d'achat de référence",
  cmup: "coût moyen du dépôt (CMUP)",
  manual: "",
};

/** Saisie d'un achat fournisseur (§13.8), sur le modèle de l'écran de vente : catalogue à gauche
 *  (stock du dépôt destinataire à titre indicatif), bon d'achat à droite. Le prix unitaire est
 *  pré-rempli avec le **prix d'achat de référence** de la version de prix en vigueur (paramétrage
 *  produit, RG-P6/P9) ; à défaut avec le CMUP du dépôt ; il reste modifiable. Le total
 *  affiché est une **estimation** : les montants de ligne sont calculés par le serveur (RG-M7). */
export function NewPurchasePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();

  const supplierList = useList(suppliers, { page: 1 });
  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const paramList = useList(productParameters, { page: 1 });
  const [supplierId, setSupplierId] = useState<number | "">("");
  const [storageId, setStorageId] = useState<number | "">("");
  const [lines, setLines] = useState<LineDraft[]>([]);
  const stockInfo = useStockMap(storageId);
  const productName = (pid: number, fallback: string) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? (fallback || `#${pid}`);

  const create = useMutation({
    mutationFn: (body: CreatePurchaseInput) => purchases.create(body),
    onSuccess: (purchase) => {
      void qc.invalidateQueries({ queryKey: ["purchases"] });
      toast.success("Achat créé (brouillon).");
      navigate(`/purchases/${purchase.id}`);
    },
  });

  function addProduct(productId: number, name: string) {
    setLines((ls) =>
      ls.some((l) => l.productId === productId)
        ? ls.map((l) =>
            l.productId === productId ? { ...l, quantityOrdered: l.quantityOrdered + 1 } : l,
          )
        : [...ls, defaultLine(productId, name)],
    );
  }

  /** Nouvelle ligne : prix de référence du produit, sinon CMUP du dépôt, sinon à saisir. */
  function defaultLine(productId: number, name: string): LineDraft {
    const ref = currentPriceOf(paramList.data?.results ?? [], productId)?.initPrice;
    const cmup = stockInfo.cost.get(productId);
    if (ref && ref > 0)
      return {
        productId,
        name,
        quantityOrdered: 1,
        priceText: priceToText(ref),
        priceSource: "reference",
      };
    if (cmup && cmup > 0)
      return {
        productId,
        name,
        quantityOrdered: 1,
        priceText: priceToText(cmup),
        priceSource: "cmup",
      };
    return { productId, name, quantityOrdered: 1, priceText: "", priceSource: "manual" };
  }

  function patch(productId: number, p: Partial<LineDraft>) {
    setLines((ls) => ls.map((l) => (l.productId === productId ? { ...l, ...p } : l)));
  }

  const estTotal = lines.reduce(
    (s, l) => s + estimateLine(l.quantityOrdered, parsePrice(l.priceText)),
    0,
  );

  function submit() {
    if (!supplierId || !storageId) return toast.error("Fournisseur et dépôt obligatoires.");
    if (lines.length === 0) return toast.error("Ajoutez au moins un produit.");
    if (lines.some((l) => l.quantityOrdered <= 0 || parsePrice(l.priceText) <= 0))
      return toast.error("Chaque ligne : quantité et prix unitaire > 0.");
    create.mutate({
      supplierId: Number(supplierId),
      storageId: Number(storageId),
      lines: lines.map((l) => ({
        productId: l.productId,
        quantityOrdered: l.quantityOrdered,
        unitPrice: parsePrice(l.priceText),
      })),
    });
  }

  return (
    <section className="pos">
      <div className="page-header">
        <h1>Nouvel achat</h1>
        <button className="btn-secondary" onClick={() => navigate("/purchases")}>
          ← Achats
        </button>
      </div>

      <ErrorBanner error={create.error} />

      <div className="pos-grid">
        <ProductCatalog
          onPick={addProduct}
          selected={(pid) => lines.some((l) => l.productId === pid)}
          hint={storageId ? (pid) => <>stock : {stockInfo.map.get(pid) ?? 0}</> : undefined}
        />

        <div className="pos-cart">
          <h2>Bon d'achat</h2>
          <div className="pos-options">
            <label className="field">
              <span className="field-label">
                Fournisseur<span className="req"> *</span>
              </span>
              <select
                value={supplierId}
                onChange={(e) => setSupplierId(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {(supplierList.data?.results ?? []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span className="field-label">
                Dépôt destinataire<span className="req"> *</span>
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
            return (
              <div key={l.productId} className="cart-line">
                <div className="cart-line-name">
                  {name}
                  {l.priceSource !== "manual" && (
                    <span className="field-help"> · {SOURCE_LABEL[l.priceSource]}</span>
                  )}
                </div>
                <label className="cart-field">
                  Qté
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={`Quantité — ${name}`}
                    value={l.quantityOrdered}
                    onChange={(e) =>
                      patch(l.productId, { quantityOrdered: parseQty(e.target.value) })
                    }
                  />
                </label>
                <label className="cart-field">
                  P.U. (Ar)
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={`Prix unitaire — ${name}`}
                    value={l.priceText}
                    onChange={(e) =>
                      patch(l.productId, { priceText: e.target.value, priceSource: "manual" })
                    }
                  />
                </label>
                <span className="cart-line-amount">
                  <MoneyDisplay amount={estimateLine(l.quantityOrdered, parsePrice(l.priceText))} />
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

          <div className="pos-total">
            <span>Total estimé</span>
            <strong>
              <MoneyDisplay amount={estTotal} />
            </strong>
          </div>
          <p className="field-help">
            Prix pré-rempli avec le prix d'achat de référence du paramétrage produit (à défaut, le
            coût moyen du dépôt), modifiable. Le montant définitif est calculé par le serveur.
          </p>

          <button
            className="pos-submit"
            onClick={submit}
            disabled={create.isPending || lines.length === 0}
          >
            {create.isPending ? "Création…" : "Créer l'achat"}
          </button>
          <p className="field-help">
            Le cycle (commande → livraison → réception) se suit depuis le détail.
          </p>
        </div>
      </div>
    </section>
  );
}
