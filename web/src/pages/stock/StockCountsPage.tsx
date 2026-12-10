import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { StatusBadge } from "@/components/StatusBadge";
import { useList } from "@/lib/hooks";
import { storages } from "@/lib/resources";
import { type CountStatus, type StockCount, stockCounts } from "@/lib/stock";

const FILTERS: { value: string; label: string; statuses: CountStatus[] | null }[] = [
  { value: "all", label: "Tous", statuses: null },
  { value: "draft", label: "À valider", statuses: ["DRAFT"] },
  { value: "validated", label: "Validés", statuses: ["VALIDATED"] },
  { value: "cancelled", label: "Annulés", statuses: ["CANCELLED"] },
];

/** Liste des inventaires physiques (§13.3, RG-S6). Un clic ouvre le détail (écarts, valider, annuler). */
export function StockCountsPage() {
  const navigate = useNavigate();
  const canCreate = can(usePrivileges(), "stock_count.manage");
  const [filter, setFilter] = useState("all");

  const list = useQuery({ queryKey: ["stock-counts"], queryFn: () => stockCounts.list() });
  const storageList = useList(storages, { page: 1 });
  const storageName = (id: number) =>
    storageList.data?.results.find((s) => s.id === id)?.name ?? `#${id}`;

  const all = list.data?.results ?? [];
  const countOf = (statuses: CountStatus[] | null) =>
    statuses ? all.filter((c) => statuses.includes(c.status)).length : all.length;
  const current = FILTERS.find((f) => f.value === filter)?.statuses ?? null;
  const rows = current ? all.filter((c) => current.includes(c.status)) : all;
  const open = (c: StockCount) => navigate(`/stock-counts/${c.id}`);

  return (
    <section>
      <div className="page-header">
        <h1>Inventaires</h1>
        {canCreate && (
          <button onClick={() => navigate("/stock-counts/new")}>Nouvel inventaire</button>
        )}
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

      <DataTable<StockCount>
        rows={list.data ? rows : undefined}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucun inventaire."
        onRowClick={open}
        columns={[
          {
            key: "reference",
            header: "Référence",
            render: (c) => c.reference ?? `— (brouillon #${c.id})`,
          },
          { key: "countDate", header: "Date" },
          { key: "storage", header: "Dépôt", render: (c) => storageName(c.storage) },
          { key: "lines", header: "Produits", align: "right", render: (c) => c.lines.length },
          {
            key: "gaps",
            header: "Écarts",
            align: "right",
            render: (c) =>
              c.status === "VALIDATED"
                ? c.lines.filter((l) => (l.difference ?? 0) !== 0).length
                : "—",
          },
          { key: "status", header: "Statut", render: (c) => <StatusBadge status={c.status} /> },
        ]}
        rowActions={(c) => (
          <button
            className="btn-link"
            onClick={(e) => {
              e.stopPropagation();
              open(c);
            }}
          >
            Voir
          </button>
        )}
      />
    </section>
  );
}
