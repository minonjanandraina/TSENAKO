import { ResourceManager } from "@/components/ResourceManager";
import { type Supplier, suppliers } from "@/lib/resources";

/** Fournisseurs (`/suppliers`). Écriture : propriétaire, gérant, agent d'approvisionnement. */
export function SuppliersPage() {
  return (
    <ResourceManager<Supplier, Record<string, unknown>>
      title="Fournisseurs"
      newLabel="Nouveau fournisseur"
      resource={suppliers}
      writePrivilege="supplier.manage"
      searchText={(r) => `${r.name} ${r.phone ?? ""} ${r.address ?? ""}`}
      columns={[
        { key: "name", header: "Nom" },
        { key: "phone", header: "Téléphone", render: (r) => r.phone ?? "—" },
        { key: "address", header: "Adresse", render: (r) => r.address ?? "—" },
        { key: "isActive", header: "Actif", render: (r) => (r.isActive ? "Oui" : "Non") },
      ]}
      fields={[
        { name: "name", label: "Nom", type: "text", required: true },
        { name: "phone", label: "Téléphone", type: "tel", placeholder: "+261 34 00 000 00" },
        { name: "address", label: "Adresse", type: "text" },
        { name: "isActive", label: "Actif", type: "checkbox" },
      ]}
      toForm={(r) => ({
        name: r.name,
        phone: r.phone ?? "",
        address: r.address ?? "",
        isActive: r.isActive,
      })}
      toPayload={(v) => v}
      createDefaults={{ isActive: true }}
    />
  );
}
