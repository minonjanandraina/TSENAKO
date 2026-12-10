import { useQuery } from "@tanstack/react-query";

import { DataTable } from "@/components/DataTable";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { payablesReport } from "@/lib/purchases";

interface SupplierRow {
  supplierId: number;
  name: string;
  debt: number;
}

/** Dettes fournisseurs (RG-A6) : agrégat par fournisseur (`/reports/payables`). Le paiement se
 *  fait depuis l'écran Achats (action « Payer » sur l'achat concerné). */
export function PayablesPage() {
  const report = useQuery({ queryKey: ["payables"], queryFn: () => payablesReport() });

  return (
    <section>
      <h1>Dettes fournisseurs</h1>
      {report.data && (
        <div className="tiles">
          <div className="tile">
            <div className="tile-label">Total dû</div>
            <div className="tile-value">
              <strong>
                <MoneyDisplay amount={report.data.total} />
              </strong>
            </div>
          </div>
        </div>
      )}
      <DataTable<SupplierRow>
        rows={report.data?.suppliers}
        isLoading={report.isLoading}
        error={report.error}
        emptyLabel="Aucune dette fournisseur."
        rowKey={(r) => r.supplierId}
        columns={[
          { key: "name", header: "Fournisseur" },
          {
            key: "debt",
            header: "Dette",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.debt} />,
          },
        ]}
      />
      <p className="field-help">Le règlement s'effectue depuis l'écran Achats (« Payer » sur l'achat).</p>
    </section>
  );
}
