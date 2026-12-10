import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { CrudForm, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { errorMessage } from "@/lib/errors";
import { type RepayInput, finance, pos } from "@/lib/pos";
import { useToast } from "@/lib/toast";

interface CustomerRow {
  customerId: number;
  name: string;
  outstanding: number;
}

/** Encours clients (RG-V10) : relevé + ancienneté + encaissement d'un remboursement de crédit. */
export function ReceivablesPage() {
  const report = useQuery({ queryKey: ["receivables"], queryFn: () => finance.receivables() });
  const [repaying, setRepaying] = useState<CustomerRow | null>(null);

  const aging = report.data?.aging;

  return (
    <section>
      <h1>Encours clients</h1>

      {report.data && (
        <>
          <div className="tiles">
            <AgingTile label="Total dû" value={report.data.total} strong />
            <AgingTile label="0–30 j" value={aging?.d0_30 ?? 0} />
            <AgingTile label="31–60 j" value={aging?.d31_60 ?? 0} />
            <AgingTile label="61–90 j" value={aging?.d61_90 ?? 0} />
            <AgingTile label="+ 90 j" value={aging?.d90_plus ?? 0} warn />
          </div>

          <DataTable<CustomerRow>
            rows={report.data.customers}
            isLoading={report.isLoading}
            error={report.error}
            emptyLabel="Aucun encours client."
            rowKey={(r) => r.customerId}
            columns={[
              { key: "name", header: "Client" },
              {
                key: "outstanding",
                header: "Encours",
                align: "right",
                render: (r) => <MoneyDisplay amount={r.outstanding} />,
              },
            ]}
            rowActions={(r) => (
              <button className="btn-link" onClick={() => setRepaying(r)}>
                Encaisser un remboursement
              </button>
            )}
          />
        </>
      )}
      {report.isLoading && <p>Chargement…</p>}

      {repaying && <RepayModal customer={repaying} onClose={() => setRepaying(null)} />}
    </section>
  );
}

function AgingTile({
  label,
  value,
  strong,
  warn,
}: {
  label: string;
  value: number;
  strong?: boolean;
  warn?: boolean;
}) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className={`tile-value${warn && value > 0 ? " field-error" : ""}`}>
        {strong ? (
          <strong>
            <MoneyDisplay amount={value} />
          </strong>
        ) : (
          <MoneyDisplay amount={value} />
        )}
      </div>
    </div>
  );
}

function RepayModal({ customer, onClose }: { customer: CustomerRow; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const sessionsQuery = useQuery({ queryKey: ["cash-sessions"], queryFn: () => pos.sessions.list() });
  const openSessions = (sessionsQuery.data?.results ?? []).filter((s) => s.status === "OPEN");

  const repay = useMutation({
    mutationFn: (body: RepayInput) => finance.repay(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["receivables"] });
      toast.success("Remboursement encaissé.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function submit(v: FormValues) {
    repay.mutate({
      customerId: customer.customerId,
      amount: Number(v.amount ?? 0),
      sessionId: Number(v.sessionId),
      mode: v.mode ? String(v.mode) : undefined,
    });
  }

  return (
    <Modal title={`Remboursement — ${customer.name}`} open onClose={onClose}>
      <p className="muted">
        Encours actuel : <MoneyDisplay amount={customer.outstanding} /> (encaissé en caisse, RG-V10).
      </p>
      <CrudForm
        fields={[
          { name: "amount", label: "Montant reçu (Ar)", type: "money", required: true },
          {
            name: "sessionId",
            label: "Session de caisse",
            type: "select",
            required: true,
            options: openSessions.map((s) => ({ value: s.id, label: `Session #${s.id}` })),
            help: openSessions.length === 0 ? "Aucune session ouverte." : undefined,
          },
          {
            name: "mode",
            label: "Moyen",
            type: "select",
            options: [
              { value: "CASH", label: "Espèces" },
              { value: "MOBILE_MONEY", label: "Mobile money" },
            ],
          },
        ]}
        submitting={repay.isPending}
        submitLabel="Encaisser"
        onSubmit={submit}
        onCancel={onClose}
      />
    </Modal>
  );
}
