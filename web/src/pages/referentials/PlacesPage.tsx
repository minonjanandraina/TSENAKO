import { useState } from "react";

import { ResourceManager } from "@/components/ResourceManager";
import { useList } from "@/lib/hooks";
import { type Storage, type Store, storages, stores, today } from "@/lib/resources";

/** Lieux : dépôts hiérarchiques (`/storages`) et points de vente (`/stores`). */
export function PlacesPage() {
  const [tab, setTab] = useState<"storages" | "stores">("storages");
  // Les deux écrans ont besoin de la liste des dépôts (parent / dépôt par défaut).
  const storageList = useList(storages, { page: 1 });
  const storageOptions = (storageList.data?.results ?? []).map((s) => ({
    value: s.id,
    label: `${s.code} — ${s.name} (niveau ${s.level})`,
  }));

  return (
    <section>
      <div className="tabs">
        <button
          className={tab === "storages" ? "tab active" : "tab"}
          onClick={() => setTab("storages")}
        >
          Dépôts
        </button>
        <button
          className={tab === "stores" ? "tab active" : "tab"}
          onClick={() => setTab("stores")}
        >
          Points de vente
        </button>
      </div>

      {tab === "storages" ? (
        <ResourceManager<Storage, Record<string, unknown>>
          title="Dépôts"
          newLabel="Nouveau dépôt"
          resource={storages}
          writePrivilege="place.manage"
          searchText={(r) => `${r.name} ${r.code} ${r.address}`}
          intro="Le niveau situe le dépôt dans la chaîne (un parent a un niveau supérieur à son enfant)."
          columns={[
            { key: "code", header: "Code" },
            { key: "name", header: "Nom" },
            { key: "address", header: "Adresse" },
            { key: "level", header: "Niveau", align: "right" },
            {
              key: "parent",
              header: "Parent",
              render: (r) =>
                r.parent
                  ? (storageOptions.find((o) => o.value === r.parent)?.label ?? String(r.parent))
                  : "—",
            },
          ]}
          fields={[
            { name: "code", label: "Code", type: "text", required: true },
            { name: "name", label: "Nom", type: "text", required: true },
            { name: "address", label: "Adresse", type: "text", required: true },
            { name: "level", label: "Niveau", type: "number", required: true },
            { name: "parent", label: "Dépôt parent", type: "select", options: storageOptions },
          ]}
          toForm={(r) => ({
            code: r.code,
            name: r.name,
            address: r.address,
            level: r.level,
            parent: r.parent ?? "",
          })}
          toPayload={(v) => ({ ...v, insertDate: today() })}
        />
      ) : (
        <ResourceManager<Store, Record<string, unknown>>
          title="Points de vente"
          newLabel="Nouveau point de vente"
          resource={stores}
          writePrivilege="place.manage"
          searchText={(r) => `${r.name} ${r.code} ${r.address}`}
          columns={[
            { key: "code", header: "Code" },
            { key: "name", header: "Nom" },
            { key: "address", header: "Adresse" },
            {
              key: "defaultStorage",
              header: "Dépôt",
              render: (r) =>
                storageOptions.find((o) => o.value === r.defaultStorage)?.label ??
                String(r.defaultStorage),
            },
          ]}
          fields={[
            { name: "code", label: "Code", type: "text", required: true },
            { name: "name", label: "Nom", type: "text", required: true },
            { name: "address", label: "Adresse", type: "text", required: true },
            {
              name: "defaultStorage",
              label: "Dépôt de vente",
              type: "select",
              required: true,
              options: storageOptions,
            },
          ]}
          toForm={(r) => ({
            code: r.code,
            name: r.name,
            address: r.address,
            defaultStorage: r.defaultStorage,
          })}
          toPayload={(v) => v}
        />
      )}
    </section>
  );
}
