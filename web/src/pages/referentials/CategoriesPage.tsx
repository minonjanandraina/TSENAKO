import { ResourceManager } from "@/components/ResourceManager";
import { useList } from "@/lib/hooks";
import { type ProductType, productTypes, today } from "@/lib/resources";

/** Catégories de produits (`/product-types`). Hiérarchie via `parent`. Référentiel global. */
export function CategoriesPage() {
  const list = useList(productTypes, { page: 1 });
  const parentOptions = (list.data?.results ?? []).map((t) => ({
    value: t.id,
    label: `${t.code ? t.code + " — " : ""}${t.name ?? ""}`,
  }));

  return (
    <ResourceManager<ProductType, Record<string, unknown>>
      title="Catégories"
      newLabel="Nouvelle catégorie"
      resource={productTypes}
      writePrivilege="catalog.manage"
      searchText={(r) => `${r.name ?? ""} ${r.code ?? ""}`}
      columns={[
        { key: "code", header: "Code" },
        { key: "name", header: "Nom" },
        {
          key: "parent",
          header: "Parent",
          render: (r) =>
            r.parent
              ? (parentOptions.find((o) => o.value === r.parent)?.label ?? String(r.parent))
              : "—",
        },
      ]}
      fields={[
        { name: "code", label: "Code", type: "text", placeholder: "ex. BOIS" },
        { name: "name", label: "Nom", type: "text", required: true },
        { name: "parent", label: "Catégorie parente", type: "select", options: parentOptions },
      ]}
      toForm={(r) => ({
        code: r.code ?? "",
        name: r.name ?? "",
        parent: r.parent ?? "",
      })}
      toPayload={(v) => ({ ...v, insertDate: today() })}
    />
  );
}
