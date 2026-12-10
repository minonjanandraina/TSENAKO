import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { type Sale, pos } from "@/lib/pos";

import { NewReturnDialog } from "./SaleReturnsPage";

/** Liste des ventes (§13.6). Un clic ouvre le détail, d'où l'on modifie, encaisse, livre,
 *  annule et gère les retours. */
export function SalesPage() {
  const navigate = useNavigate();
  const privileges = usePrivileges();
  const canSell = can(privileges, "sale.create");
  const canReturn = can(privileges, "sale_return.create");
  const [returning, setReturning] = useState<Sale | null>(null);

  const sales = useQuery({ queryKey: ["sales"], queryFn: () => pos.sales.list() });
  const open = (s: Sale) => navigate(`/sales/${s.id}`);

  return (
    <section>
      <div className="page-header">
        <h1>Ventes</h1>
        {canSell && <button onClick={() => navigate("/sales/new")}>Nouvelle vente</button>}
      </div>

      <DataTable<Sale>
        rows={sales.data?.results}
        isLoading={sales.isLoading}
        error={sales.error}
        emptyLabel="Aucune vente."
        onRowClick={open}
        columns={[
          {
            key: "reference",
            header: "Référence",
            render: (s) => s.reference ?? `— (brouillon #${s.id})`,
          },
          { key: "saleDate", header: "Date" },
          { key: "status", header: "Statut", render: (s) => <StatusBadge status={s.status} /> },
          {
            key: "totalAmount",
            header: "Total",
            align: "right",
            render: (s) => <MoneyDisplay amount={s.totalAmount} />,
          },
          { key: "paymentType", header: "Paiement", render: (s) => s.paymentType ?? "—" },
        ]}
        rowActions={(s) => (
          <>
            {s.status === "booked" && canReturn && (
              <button
                className="btn-link"
                disabled={!s.lines.some((l) => (l.returnableQuantity ?? 0) > 0)}
                title="Retour client sur vente livrée (RG-V9)"
                onClick={(e) => {
                  e.stopPropagation();
                  setReturning(s);
                }}
              >
                Retour
              </button>
            )}
            <button
              className="btn-link"
              onClick={(e) => {
                e.stopPropagation();
                open(s);
              }}
            >
              Voir
            </button>
          </>
        )}
      />

      {returning && <NewReturnDialog sale={returning} onClose={() => setReturning(null)} />}
    </section>
  );
}
