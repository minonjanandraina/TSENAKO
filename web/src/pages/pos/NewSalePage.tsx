import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { can, usePrivileges, useSession } from "@/auth/session";
import { ErrorBanner } from "@/components/ErrorBanner";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { useList } from "@/lib/hooks";
import { estimateLine, parseAriary } from "@/lib/money";
import { type CreateSaleInput, type Sale, type SaleType, type UpdateSaleInput, pos } from "@/lib/pos";
import { customers, productParameters, products, stores } from "@/lib/resources";
import { useToast } from "@/lib/toast";
import { ProductCatalog } from "@/pages/stock/ProductCatalog";
import { useStockMap } from "@/pages/stock/stockInput";

interface CartLine {
  productId: number;
  name: string;
  quantity: number;
  discountAmount: number;
}

/** Écran de vente (POS, §13.6) : panier, remise, type, client. Enregistre une vente `init`
 *  (`POST /sales`) ou, via `/sales/:id/edit`, la modifie tant qu'elle n'est pas encaissée
 *  (`PUT /sales/{id}`). Après enregistrement, on ouvre le détail (d'où l'on encaisse).
 *  Le total affiché est une **estimation** ; le montant réel est celui renvoyé par le serveur (§4). */
export function NewSalePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const { id } = useParams();
  const editId = id ? Number(id) : null;
  const existing = useQuery({
    queryKey: ["sales", editId],
    queryFn: () => pos.sales.get(editId as number),
    enabled: editId !== null,
  });
  const privileges = usePrivileges();
  const storeId =
    useSession((s) => s.activeStoreId) ?? useSession.getState().context?.stores[0]?.id ?? null;
  const isManager = can(privileges, "sale.discount_override");

  const productList = useList(products, { page: 1 });
  const paramList = useList(productParameters, { page: 1 });
  const customerList = useList(customers, { page: 1 });

  // Stock disponible au magasin : dépôt par défaut du point de vente, celui que la livraison
  // débite. Indication seulement — le serveur refait le contrôle à la livraison (RG-S3).
  const saleStoreId = existing.data?.store ?? storeId;
  const storeQuery = useQuery({
    queryKey: [stores.path, saleStoreId],
    queryFn: () => stores.get(saleStoreId as number),
    enabled: saleStoreId !== null,
  });
  const storeStock = useStockMap(storeQuery.data?.defaultStorage);
  const available = (pid: number) => storeStock.map.get(pid) ?? 0;

  const [cart, setCart] = useState<CartLine[]>([]);
  const [saleType, setSaleType] = useState<SaleType>("retail");
  const [customerId, setCustomerId] = useState<number | "">("");
  const [globalDiscount, setGlobalDiscount] = useState(0);
  const [override, setOverride] = useState(false);
  const [prefilled, setPrefilled] = useState(false);

  // Mode modification : pré-remplir une seule fois depuis la vente du serveur.
  useEffect(() => {
    const sale = existing.data;
    if (!sale || prefilled) return;
    setCart(
      sale.lines.map((l) => ({
        productId: l.product,
        name: "",
        quantity: l.quantity,
        discountAmount: l.discountAmount,
      })),
    );
    setSaleType(sale.type);
    setCustomerId(sale.customer ?? "");
    setGlobalDiscount(sale.discountAmount);
    setPrefilled(true);
  }, [existing.data, prefilled]);

  const productOf = (pid: number) => productList.data?.results.find((p) => p.id === pid);
  const productName = (pid: number, fallback: string) =>
    productOf(pid)?.name ?? (fallback || `#${pid}`);

  // Carte de prix (estimation d'affichage) : retail → retailSalesAmount, wholesale → wholesalePrice.
  const priceMap = useMemo(() => {
    const map = new Map<number, { retail: number; wholesale: number | null }>();
    for (const p of paramList.data?.results ?? []) {
      if (p.isActive && !map.has(p.product)) {
        map.set(p.product, { retail: p.retailSalesAmount ?? 0, wholesale: p.wholesalePrice });
      }
    }
    return map;
  }, [paramList.data]);

  function unitPrice(productId: number): number {
    const row = priceMap.get(productId);
    if (!row) return 0;
    return saleType === "wholesale" ? (row.wholesale ?? 0) : row.retail;
  }

  function addProduct(productId: number, name: string) {
    setCart((c) =>
      c.some((l) => l.productId === productId)
        ? c.map((l) => (l.productId === productId ? { ...l, quantity: l.quantity + 1 } : l))
        : [...c, { productId, name, quantity: 1, discountAmount: 0 }],
    );
  }

  function updateLine(productId: number, patch: Partial<CartLine>) {
    setCart((c) => c.map((l) => (l.productId === productId ? { ...l, ...patch } : l)));
  }

  function removeLine(productId: number) {
    setCart((c) => c.filter((l) => l.productId !== productId));
  }

  const estTotal =
    cart.reduce((sum, l) => sum + estimateLine(l.quantity, unitPrice(l.productId)) - l.discountAmount, 0) -
    globalDiscount;

  const saveMut = useMutation({
    mutationFn: (body: CreateSaleInput): Promise<Sale> => {
      if (editId === null) return pos.sales.create(body);
      const update: UpdateSaleInput = { ...body };
      delete (update as Partial<CreateSaleInput>).storeId;
      return pos.sales.update(editId, update);
    },
    onSuccess: (sale) => {
      void qc.invalidateQueries({ queryKey: ["sales"] });
      toast.success(`Vente enregistrée. Total : ${sale.totalAmount} Ar.`);
      navigate(`/sales/${sale.id}`);
    },
    // L'erreur (dont RG-V7 remise > seuil) est affichée par <ErrorBanner error={saveMut.error} />.
  });

  function submit() {
    if (editId === null && !storeId) {
      toast.error("Aucun point de vente actif.");
      return;
    }
    if (cart.length === 0) {
      toast.error("Ajoutez au moins un produit.");
      return;
    }
    if (saleType === "wholesale" && !customerId) {
      toast.error("Vente en gros : client obligatoire (RG-V6).");
      return;
    }
    const body: CreateSaleInput = {
      storeId: storeId ?? 0,
      saleType,
      discountAmount: globalDiscount,
      discountOverride: override,
      lines: cart.map((l) => ({
        productId: l.productId,
        quantity: l.quantity,
        discountAmount: l.discountAmount || undefined,
      })),
    };
    if (customerId) body.customerId = Number(customerId);
    saveMut.mutate(body);
  }

  if (editId !== null) {
    if (existing.error) return <ErrorBanner error={existing.error} />;
    if (!existing.data) return <p>Chargement…</p>;
    if (existing.data.status !== "init") {
      return (
        <section>
          <p className="muted">Cette vente n'est plus modifiable (déjà encaissée ou annulée).</p>
          <button className="btn-secondary" onClick={() => navigate(`/sales/${editId}`)}>
            ← Retour au détail
          </button>
        </section>
      );
    }
  }

  return (
    <section className="pos">
      <div className="page-header">
        <h1>{editId === null ? "Nouvelle vente" : `Modifier la vente brouillon #${editId}`}</h1>
        <button
          className="btn-secondary"
          onClick={() => navigate(editId === null ? "/sales" : `/sales/${editId}`)}
        >
          {editId === null ? "← Ventes" : "← Détail"}
        </button>
      </div>

      <ErrorBanner error={saveMut.error} />

      <div className="pos-grid">
        {/* Catalogue : recherche nom/code, filtre catégorie, code sur chaque tuile. */}
        <ProductCatalog
          onPick={addProduct}
          hint={(pid) => (
            <>
              <MoneyDisplay amount={unitPrice(pid)} />
              {storeStock.isFetched && (
                <span className={available(pid) > 0 ? undefined : "field-error"}>
                  {" "}
                  · stock : {available(pid)}
                </span>
              )}
            </>
          )}
          selected={(pid) => cart.some((l) => l.productId === pid)}
        />

        {/* Panier */}
        <div className="pos-cart">
          <h2>Panier</h2>
          {cart.length === 0 && <p className="muted">Panier vide.</p>}
          {cart.map((l) => (
            <div key={l.productId} className="cart-line">
              <div className="cart-line-name">
                {productOf(l.productId)?.code && (
                  <span className="cart-line-code">{productOf(l.productId)?.code}</span>
                )}
                {productName(l.productId, l.name)}
                {storeStock.isFetched && (
                  <span
                    className={
                      l.quantity > available(l.productId) ? "field-help field-error" : "field-help"
                    }
                  >
                    {" "}
                    · stock magasin : {available(l.productId)}
                    {l.quantity > available(l.productId) && " — insuffisant pour livrer"}
                  </span>
                )}
              </div>
              <label className="cart-field">
                Qté
                <input
                  type="text"
                  inputMode="decimal"
                  value={l.quantity}
                  onChange={(e) =>
                    updateLine(l.productId, { quantity: Number(e.target.value.replace(",", ".")) || 0 })
                  }
                />
              </label>
              <label className="cart-field">
                Remise
                <input
                  type="text"
                  inputMode="numeric"
                  value={l.discountAmount || ""}
                  onChange={(e) => updateLine(l.productId, { discountAmount: parseAriary(e.target.value) })}
                />
              </label>
              <span className="cart-line-amount">
                <MoneyDisplay amount={estimateLine(l.quantity, unitPrice(l.productId)) - l.discountAmount} />
              </span>
              <button className="btn-link btn-danger" onClick={() => removeLine(l.productId)} aria-label="Retirer">
                ×
              </button>
            </div>
          ))}

          <div className="pos-options">
            <div className="field">
              <span className="field-label">Type</span>
              <div className="segmented" role="group" aria-label="Type de vente">
                {(
                  [
                    { value: "retail", label: "Détail" },
                    { value: "wholesale", label: "Gros" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    className={saleType === opt.value ? "seg active" : "seg"}
                    aria-pressed={saleType === opt.value}
                    onClick={() => setSaleType(opt.value as SaleType)}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
            <label className="field">
              <span className="field-label">
                Client{saleType === "wholesale" ? <span className="req"> *</span> : ""}
              </span>
              <select value={customerId} onChange={(e) => setCustomerId(e.target.value ? Number(e.target.value) : "")}>
                <option value="">—</option>
                {(customerList.data?.results ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span className="field-label">Remise globale (Ar)</span>
              <input
                type="text"
                inputMode="numeric"
                value={globalDiscount || ""}
                onChange={(e) => setGlobalDiscount(parseAriary(e.target.value))}
              />
            </label>
            {isManager && (
              <label className="field field-inline">
                <input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />
                <span>Remise exceptionnelle (validation responsable, RG-V7)</span>
              </label>
            )}
          </div>

          <div className="pos-total">
            <span>Total estimé</span>
            <strong>
              <MoneyDisplay amount={Math.max(0, estTotal)} />
            </strong>
          </div>
          <p className="field-help">Le montant définitif est calculé par le serveur.</p>

          <button className="pos-submit" onClick={submit} disabled={saveMut.isPending || cart.length === 0}>
            {saveMut.isPending ? "Enregistrement…" : "Enregistrer"}
          </button>
          <p className="field-help">L'encaissement se fait ensuite depuis le détail de la vente.</p>
        </div>
      </div>
    </section>
  );
}
