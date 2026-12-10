import { type ReactNode, useState } from "react";

import { useList } from "@/lib/hooks";
import { products } from "@/lib/resources";

/** Catalogue cliquable (même ergonomie que l'écran de vente) : recherche + tuiles produit.
 *  `hint` affiche une info par tuile (ex. stock du dépôt), `selected` marque les produits déjà ajoutés. */
export function ProductCatalog({
  onPick,
  hint,
  selected,
  toolbar,
}: {
  onPick: (productId: number, name: string) => void;
  hint?: (productId: number) => ReactNode;
  selected?: (productId: number) => boolean;
  toolbar?: ReactNode;
}) {
  const productList = useList(products, { page: 1 });
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  const filtered = (productList.data?.results ?? []).filter((p) =>
    q ? `${p.name} ${p.code}`.toLowerCase().includes(q) : true,
  );

  return (
    <div className="pos-catalog">
      <div className="row-inline catalog-toolbar">
        <input
          className="search"
          type="search"
          placeholder="Rechercher un produit…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {toolbar}
      </div>
      <div className="pos-products">
        {productList.isLoading && <p>Chargement…</p>}
        {filtered.map((p) => (
          <button
            key={p.id}
            type="button"
            className={selected?.(p.id) ? "pos-product selected" : "pos-product"}
            onClick={() => onPick(p.id, p.name)}
          >
            <span className="pos-product-name">{p.name}</span>
            <span className="muted">
              {p.code}
              {hint ? <> · {hint(p.id)}</> : null}
            </span>
          </button>
        ))}
        {!productList.isLoading && filtered.length === 0 && <p className="muted">Aucun produit.</p>}
      </div>
    </div>
  );
}
