import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { StatusBadge } from "@/components/StatusBadge";
import { useList } from "@/lib/hooks";
import { storages } from "@/lib/resources";
import { type Replenishment, type ReplenishmentStatus, replenishments } from "@/lib/stock";

const FILTERS: { value: string; label: string; statuses: ReplenishmentStatus[] | null }[] = [
  { value: "all", label: "Toutes", statuses: null },
  { value: "draft", label: "Brouillons", statuses: ["DRAFT"] },
  { value: "requested", label: "À approuver", statuses: ["REQUESTED"] },
  { value: "approved", label: "À satisfaire", statuses: ["APPROVED"] },
  { value: "closed", label: "Clôturées", statuses: ["FULFILLED", "REJECTED", "CANCELLED"] },
];

/** Liste des demandes de réappro inter-dépôts (§13.3, RG-S4/S8). Un clic ouvre le détail,
 *  d'où l'on soumet, approuve/rejette et satisfait (transfert). */
export function ReplenishmentsPage() {
  const navigate = useNavigate();
  const canRequest = can(usePrivileges(), "replenishment.request");
  const [filter, setFilter] = useState("all");

  const list = useQuery({ queryKey: ["replenishments"], queryFn: () => replenishments.list() });
  const storageList = useList(storages, { page: 1 });
  const storageName = (id: number) =>
    storageList.data?.results.find((s) => s.id === id)?.name ?? `#${id}`;

  const all = list.data?.results ?? [];
  const countOf = (statuses: ReplenishmentStatus[] | null) =>
    statuses ? all.filter((r) => statuses.includes(r.status)).length : all.length;
  const current = FILTERS.find((f) => f.value === filter)?.statuses ?? null;
  const rows = current ? all.filter((r) => current.includes(r.status)) : all;
  const open = (r: Replenishment) => navigate(`/replenishments/${r.id}`);

  return (
    <section>
      <div className="page-header">
        <h1>Réapprovisionnements</h1>
        {canRequest && (
          <button onClick={() => navigate("/replenishments/new")}>Nouvelle demande</button>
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

      <DataTable<Replenishment>
        rows={list.data ? rows : undefined}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucune demande."
        onRowClick={open}
        columns={[
          {
            key: "reference",
            header: "Référence",
            render: (r) => r.reference ?? `— (brouillon #${r.id})`,
          },
          { key: "requestDate", header: "Date" },
          {
            key: "requesterStorage",
            header: "Demandeur",
            render: (r) => storageName(r.requesterStorage),
          },
          {
            key: "supplierStorage",
            header: "Fournisseur",
            render: (r) => storageName(r.supplierStorage),
          },
          {
            key: "lines",
            header: "Produits",
            align: "right",
            render: (r) => r.lines.length,
          },
          { key: "status", header: "Statut", render: (r) => <StatusBadge status={r.status} /> },
        ]}
        rowActions={(r) => (
          <button
            className="btn-link"
            onClick={(e) => {
              e.stopPropagation();
              open(r);
            }}
          >
            Voir
          </button>
        )}
      />
    </section>
  );
}
