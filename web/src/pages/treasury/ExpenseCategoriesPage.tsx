import { useQuery } from "@tanstack/react-query";

import { MoneyDisplay } from "@/components/MoneyDisplay";
import { ResourceManager } from "@/components/ResourceManager";
import { accounting } from "@/lib/accounting";
import { today } from "@/lib/resources";
import { type ExpenseCategory, expenseCategories } from "@/lib/treasury";

/** Catégories de dépense (`/expense-categories`, RG-D1/D3/D4) : compte de charge (classe 6),
 *  budget mensuel, seuil de validation. Lecture : tous ; écriture : propriétaire. */
export function ExpenseCategoriesPage() {
  const accounts = useQuery({ queryKey: ["gl-accounts"], queryFn: () => accounting.accounts() });
  // RG-D1 : une catégorie de dépense pointe un compte de charge (classe 6 du PCG).
  const chargeOptions = (accounts.data?.results ?? [])
    .filter((a) => a.isActive && a.code.startsWith("6"))
    .map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` }));

  return (
    <ResourceManager<ExpenseCategory, Record<string, unknown>>
      title="Catégories de dépense"
      newLabel="Nouvelle catégorie"
      resource={expenseCategories}
      writePrivilege="expense_category.manage"
      searchText={(r) => `${r.name} ${r.glAccountCode ?? ""}`}
      intro={
        <p className="muted">
          Au-delà du <strong>seuil de validation</strong>, une dépense reste « à valider » sans
          décaissement (RG-D3).
        </p>
      }
      columns={[
        { key: "name", header: "Nom" },
        { key: "glAccountCode", header: "Compte", render: (r) => r.glAccountCode ?? "—" },
        {
          key: "monthlyBudget",
          header: "Budget mensuel",
          align: "right",
          render: (r) =>
            r.monthlyBudget != null ? <MoneyDisplay amount={r.monthlyBudget} /> : "—",
        },
        {
          key: "approvalThreshold",
          header: "Seuil de validation",
          align: "right",
          render: (r) =>
            r.approvalThreshold != null ? <MoneyDisplay amount={r.approvalThreshold} /> : "—",
        },
        { key: "isActive", header: "Active", render: (r) => (r.isActive ? "Oui" : "Non") },
      ]}
      fields={[
        { name: "name", label: "Nom", type: "text", required: true },
        {
          name: "glAccountCode",
          label: "Compte de charge (classe 6)",
          type: "select",
          options: chargeOptions,
        },
        { name: "monthlyBudget", label: "Budget mensuel (Ar)", type: "money" },
        { name: "approvalThreshold", label: "Seuil de validation (Ar)", type: "money" },
        { name: "isActive", label: "Active", type: "checkbox" },
      ]}
      createDefaults={{ isActive: true }}
      toForm={(r) => ({
        name: r.name,
        glAccountCode: r.glAccountCode ?? "",
        monthlyBudget: r.monthlyBudget ?? "",
        approvalThreshold: r.approvalThreshold ?? "",
        isActive: r.isActive,
      })}
      toPayload={(v) => ({
        name: v.name,
        glAccountCode: v.glAccountCode || null,
        monthlyBudget:
          v.monthlyBudget === "" || v.monthlyBudget === undefined ? null : Number(v.monthlyBudget),
        approvalThreshold:
          v.approvalThreshold === "" || v.approvalThreshold === undefined
            ? null
            : Number(v.approvalThreshold),
        isActive: Boolean(v.isActive),
        insertDate: today(),
      })}
    />
  );
}
