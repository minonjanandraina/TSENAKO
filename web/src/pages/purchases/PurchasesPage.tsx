import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { useList } from "@/lib/hooks";
import { type Purchase, type PurchaseStatus, purchases } from "@/lib/purchases";
import { suppliers } from "@/lib/resources";

const FILTERS: { value: string; label: string; statuses: PurchaseStatus[] | null }[] = [
  { value: "all", label: "Tous", statuses: null },
  { value: "progress", label: "En cours", statuses: ["DRAFT", "ORDERED", "PURCHASED", "LABELED"] },
  { value: "delivered", label: "À réceptionner", statuses: ["DELIVERED"] },
  { value: "received", label: "Réceptionnés", statuses: ["RECEIVED"] },
  { value: "cancelled", label: "Annulés", statuses: ["CANCELLED"] },
];

/** Liste des achats fournisseur (§13.8). Un clic ouvre le détail, d'où l'on avance le cycle,
 *  réceptionne (entrée en stock), paie et annule. */
export function PurchasesPage() {
  const navigate = useNavigate();
  const canBuy = can(usePrivileges(), "purchase.manage");
  const [filter, setFilter] = useState("all");

  const list = useQuery({ queryKey: ["purchases"], queryFn: () => purchases.list() });
  const supplierList = useList(suppliers, { page: 1 });
  const supplierName = (id: number) =>
    supplierList.data?.results.find((s) => s.id === id)?.name ?? `#${id}`;

  const all = list.data?.results ?? [];
  const countOf = (statuses: PurchaseStatus[] | null) =>
    statuses ? all.filter((p) => statuses.includes(p.status)).length : all.length;
  const current = FILTERS.find((f) => f.value === filter)?.statuses ?? null;
  const rows = current ? all.filter((p) => current.includes(p.status)) : all;
  const open = (p: Purchase) => navigate(`/purchases/${p.id}`);

  return (
    <section>
      <div className="page-header">
        <h1>Achats</h1>
        {canBuy && <button onClick={() => navigate("/purchases/new")}>Nouvel achat</button>}
      </div>

      <div className="segmented list-filter" role="group" aria-label="Filtrer par statut">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            className={filter === f.value ? "seg active" : "seg"}
            aria-pressed={filter === f.value}
            onClick={() => setFilter(f.value)}
          >
            {f.label} ({countOf(f.statuses)})
          </button>
        ))}
      </div>

      <DataTable<Purchase>
        rows={list.data ? rows : undefined}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucun achat."
        onRowClick={open}
        columns={[
          {
            key: "reference",
            header: "Référence",
            render: (p) => p.reference ?? `— (brouillon #${p.id})`,
          },
          { key: "orderDate", header: "Commandé le", render: (p) => p.orderDate ?? "—" },
          { key: "supplier", header: "Fournisseur", render: (p) => supplierName(p.supplier) },
          { key: "lines", header: "Produits", align: "right", render: (p) => p.lines.length },
          { key: "status", header: "Statut", render: (p) => <StatusBadge status={p.status} /> },
          {
            key: "totalAmount",
            header: "Total",
            align: "right",
            render: (p) => <MoneyDisplay amount={p.totalAmount} />,
          },
        ]}
        rowActions={(p) => (
          <button
            className="btn-link"
            onClick={(e) => {
              e.stopPropagation();
              open(p);
            }}
          >
            Voir
          </button>
        )}
      />
    </section>
  );
}
