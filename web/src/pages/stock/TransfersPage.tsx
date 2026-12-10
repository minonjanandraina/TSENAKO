import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { StatusBadge } from "@/components/StatusBadge";
import { useList } from "@/lib/hooks";
import { storages } from "@/lib/resources";
import { type Transfer, type TransferStatus, transfers } from "@/lib/stock";

const FILTERS: { value: string; label: string; statuses: TransferStatus[] | null }[] = [
  { value: "all", label: "Tous", statuses: null },
  { value: "preparation", label: "En préparation", statuses: ["PREPARATION"] },
  { value: "sent", label: "À réceptionner", statuses: ["SENT"] },
  { value: "received", label: "Reçus", statuses: ["RECEIVED"] },
  { value: "cancelled", label: "Annulés", statuses: ["CANCELLED"] },
];

/** Liste des transferts entre dépôts (document, RG-S10). Un clic ouvre le détail, d'où l'on
 *  modifie, envoie, réceptionne ou annule. */
export function TransfersPage() {
  const navigate = useNavigate();
  const canSend = can(usePrivileges(), "transfer.send");
  const [filter, setFilter] = useState("all");

  const list = useQuery({ queryKey: ["transfers"], queryFn: () => transfers.list() });
  const storageList = useList(storages, { page: 1 });
  const storageName = (id: number) =>
    storageList.data?.results.find((s) => s.id === id)?.name ?? `#${id}`;

  const all = list.data?.results ?? [];
  const countOf = (statuses: TransferStatus[] | null) =>
    statuses ? all.filter((t) => statuses.includes(t.status)).length : all.length;
  const current = FILTERS.find((f) => f.value === filter)?.statuses ?? null;
  const rows = current ? all.filter((t) => current.includes(t.status)) : all;
  const open = (t: Transfer) => navigate(`/transfers/${t.id}`);

  return (
    <section>
      <div className="page-header">
        <h1>Transferts entre dépôts</h1>
        {canSend && <button onClick={() => navigate("/transfers/new")}>Nouveau transfert</button>}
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

      <DataTable<Transfer>
        rows={list.data ? rows : undefined}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucun transfert."
        onRowClick={open}
        columns={[
          {
            key: "reference",
            header: "Référence",
            render: (t) => t.reference ?? `— (en préparation #${t.id})`,
          },
          { key: "transferDate", header: "Date" },
          { key: "sourceStorage", header: "De", render: (t) => storageName(t.sourceStorage) },
          {
            key: "destinationStorage",
            header: "Vers",
            render: (t) => storageName(t.destinationStorage),
          },
          { key: "lines", header: "Produits", align: "right", render: (t) => t.lines.length },
          { key: "status", header: "Statut", render: (t) => <StatusBadge status={t.status} /> },
        ]}
        rowActions={(t) => (
          <button
            className="btn-link"
            onClick={(e) => {
              e.stopPropagation();
              open(t);
            }}
          >
            Voir
          </button>
        )}
      />
    </section>
  );
}
