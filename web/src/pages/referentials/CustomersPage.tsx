import { MoneyDisplay } from "@/components/MoneyDisplay";
import { ResourceManager } from "@/components/ResourceManager";
import { type Customer, customers } from "@/lib/resources";

/** Clients (`/customers`). Téléphone normalisé +261… (RG-V11), plafond de crédit (RG-V6). */
export function CustomersPage() {
  return (
    <ResourceManager<Customer, Record<string, unknown>>
      title="Clients"
      newLabel="Nouveau client"
      resource={customers}
      // Les vendeurs et caissiers créent des clients (write_roles serveur).
      writePrivilege="customer.manage"
      searchText={(r) => `${r.name} ${r.phone ?? ""}`}
      columns={[
        { key: "name", header: "Nom" },
        { key: "phone", header: "Téléphone", render: (r) => r.phone ?? "—" },
        {
          key: "creditLimit",
          header: "Plafond de crédit",
          align: "right",
          render: (r) => (r.creditLimit != null ? <MoneyDisplay amount={r.creditLimit} /> : "—"),
        },
      ]}
      fields={[
        { name: "name", label: "Nom", type: "text", required: true },
        {
          name: "phone",
          label: "Téléphone",
          type: "tel",
          placeholder: "+261 34 00 000 00",
          help: "Format international +261… (RG-V11).",
        },
        {
          name: "creditLimit",
          label: "Plafond de crédit (Ar)",
          type: "money",
          help: "Laisser vide pour aucun plafond.",
        },
      ]}
      toForm={(r) => ({
        name: r.name,
        phone: r.phone ?? "",
        creditLimit: r.creditLimit ?? "",
      })}
      toPayload={(v) => v}
    />
  );
}
