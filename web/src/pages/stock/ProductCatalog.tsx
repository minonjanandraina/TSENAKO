import { type ReactNode, useMemo, useState } from "react";

import { useList } from "@/lib/hooks";
import { type ProductType, products, productTypes } from "@/lib/resources";

/** Catégories enfants directes de `parent` (racines si `null`, y compris celles dont le parent
 *  est inconnu), triées par nom. */
function childrenOf(types: ProductType[], parent: number | null): ProductType[] {
  const known = new Set(types.map((t) => t.id));
  return types
    .filter((t) =>
      parent === null ? t.parent === null || !known.has(t.parent) : t.parent === parent,
    )
    .sort((a, b) => (a.name ?? "").localeCompare(b.name ?? ""));
}

/** Chemin racine → catégorie choisie (pour afficher une rangée de boutons par niveau). */
function pathTo(types: ProductType[], id: number | null): number[] {
  const path: number[] = [];
  let cur = id;
  while (cur !== null && !path.includes(cur)) {
    path.unshift(cur);
    cur = types.find((t) => t.id === cur)?.parent ?? null;
  }
  return path;
}

/** Une catégorie et toutes ses sous-catégories (les catégories sont hiérarchiques). */
function withDescendants(types: ProductType[], root: number): Set<number> {
  const ids = new Set([root]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const t of types) {
      if (t.parent !== null && ids.has(t.parent) && !ids.has(t.id)) {
        ids.add(t.id);
        grew = true;
      }
    }
  }
  return ids;
}

/** Catalogue cliquable (vente, achat, réappro, inventaire, transfert) : recherche (nom ou code),
 *  filtre par catégorie (sous-catégories comprises) et tuiles produit avec leur code.
 *  `hint` affiche une info par tuile (ex. prix, stock du dépôt), `selected` marque les produits
 *  déjà ajoutés. */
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
  const typeList = useList(productTypes, { page: 1 });
  const types = useMemo(() => typeList.data?.results ?? [], [typeList.data]);

  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<number | null>(null);
  const allowed = useMemo(
    () => (category === null ? null : withDescendants(types, category)),
    [types, category],
  );
  // Une rangée de boutons par niveau : racines, puis les sous-catégories de chaque niveau choisi.
  const path = pathTo(types, category);
  const rows = [null, ...path]
    .map((parent) => ({ parent, items: childrenOf(types, parent) }))
    .filter((r) => r.items.length > 0);
  // Re-cliquer une catégorie active la désélectionne (retour au niveau parent).
  const pick = (id: number) =>
    setCategory(id === category ? (types.find((t) => t.id === id)?.parent ?? null) : id);

  const q = search.trim().toLowerCase();
  const filtered = (productList.data?.results ?? []).filter(
    (p) =>
      (!q || `${p.name} ${p.code} ${p.barcode ?? ""}`.toLowerCase().includes(q)) &&
      (!allowed || allowed.has(p.productType)),
  );

  return (
    <div className="pos-catalog">
      <div className="row-inline catalog-toolbar">
        <input
          className="search"
          type="search"
          placeholder="Rechercher (nom, code, code-barres)…"
          aria-label="Rechercher un produit"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {toolbar}
      </div>
      {rows.map((row, depth) => (
        <div
          key={row.parent ?? "root"}
          className={depth === 0 ? "category-chips" : "category-chips sub"}
          role="group"
          aria-label={depth === 0 ? "Catégories" : "Sous-catégories"}
        >
          {depth === 0 && (
            <button
              type="button"
              className={category === null ? "cat-chip active" : "cat-chip"}
              aria-pressed={category === null}
              onClick={() => setCategory(null)}
            >
              Toutes
            </button>
          )}
          {row.items.map((t) => {
            const active = path.includes(t.id);
            return (
              <button
                key={t.id}
                type="button"
                className={active ? "cat-chip active" : "cat-chip"}
                aria-pressed={active}
                title={t.code ?? undefined}
                onClick={() => pick(t.id)}
              >
                {t.name ?? t.code ?? `#${t.id}`}
              </button>
            );
          })}
        </div>
      ))}
      <div className="pos-products">
        {productList.isLoading && <p>Chargement…</p>}
        {filtered.map((p) => (
          <button
            key={p.id}
            type="button"
            className={selected?.(p.id) ? "pos-product selected" : "pos-product"}
            onClick={() => onPick(p.id, p.name)}
          >
            <span className="pos-product-code">{p.code}</span>
            <span className="pos-product-name">{p.name}</span>
            {hint && <span className="muted">{hint(p.id)}</span>}
          </button>
        ))}
        {!productList.isLoading && filtered.length === 0 && (
          <p className="muted">Aucun produit{category !== null || q ? " pour ce filtre" : ""}.</p>
        )}
      </div>
    </div>
  );
}
