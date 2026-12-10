import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { can, usePrivileges } from "@/auth/session";
import { CrudForm, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/lib/toast";
import { errorMessage } from "@/lib/errors";
import { type CashSession, pos } from "@/lib/pos";


/** Sessions de caisse (§13.7, RG-C1…C6) : ouvrir, lister, clôturer avec écart affiché. */
export function CashPage() {
  const privileges = usePrivileges();
  const canWrite = can(privileges, "cash_session.manage");
  const qc = useQueryClient();
  const toast = useToast();

  const sessions = useQuery({ queryKey: ["cash-sessions"], queryFn: () => pos.sessions.list() });
  const registers = useQuery({ queryKey: ["cash-registers"], queryFn: () => pos.registers() });
  const coffres = useQuery({ queryKey: ["coffres"], queryFn: () => pos.coffres() });

  const [opening, setOpening] = useState(false);
  const [closing, setClosing] = useState<CashSession | null>(null);

  const openMut = useMutation({
    mutationFn: (v: { cashRegisterId: number; coffreId: number; initialFloat: number }) =>
      pos.sessions.open(v),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["cash-sessions"] });
      toast.success("Session ouverte.");
      setOpening(false);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const closeMut = useMutation({
    mutationFn: (v: { id: number; countedAmount: number }) =>
      pos.sessions.close(v.id, { countedAmount: v.countedAmount }),
    onSuccess: (session) => {
      void qc.invalidateQueries({ queryKey: ["cash-sessions"] });
      const d = session.difference ?? 0;
      toast.success(
        d === 0
          ? "Caisse clôturée, aucun écart."
          : `Caisse clôturée. Écart : ${d > 0 ? "+" : ""}${d} Ar.`,
      );
      setClosing(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const registerName = (id: number) =>
    registers.data?.results.find((r) => r.id === id)?.name ?? `Caisse ${id}`;

  const hasOpenSession = sessions.data?.results.some((s) => s.status === "OPEN");

  function submitOpen(v: FormValues) {
    openMut.mutate({
      cashRegisterId: Number(v.cashRegisterId),
      coffreId: Number(v.coffreId),
      initialFloat: Number(v.initialFloat ?? 0),
    });
  }

  function submitClose(v: FormValues) {
    if (closing) closeMut.mutate({ id: closing.id, countedAmount: Number(v.countedAmount ?? 0) });
  }

  return (
    <section>
      <div className="page-header">
        <h1>Caisse</h1>
        {canWrite && (
          <button onClick={() => setOpening(true)} disabled={hasOpenSession}>
            Ouvrir une session
          </button>
        )}
      </div>
      {hasOpenSession && <p className="muted">Une session est déjà ouverte (RG-C1).</p>}

      <DataTable<CashSession>
        rows={sessions.data?.results}
        isLoading={sessions.isLoading}
        error={sessions.error}
        emptyLabel="Aucune session."
        columns={[
          { key: "cashRegister", header: "Caisse", render: (s) => registerName(s.cashRegister) },
          { key: "status", header: "Statut", render: (s) => <StatusBadge status={s.status} /> },
          { key: "openedAt", header: "Ouverte le", render: (s) => fmtDate(s.openedAt) },
          {
            key: "initialFloat",
            header: "Fond",
            align: "right",
            render: (s) => <MoneyDisplay amount={s.initialFloat} />,
          },
          {
            key: "theoreticalAmount",
            header: "Théorique",
            align: "right",
            render: (s) =>
              s.theoreticalAmount != null ? <MoneyDisplay amount={s.theoreticalAmount} /> : "—",
          },
          {
            key: "counted",
            header: "Compté",
            align: "right",
            render: (s) => (s.countedAmount != null ? <MoneyDisplay amount={s.countedAmount} /> : "—"),
          },
          {
            key: "difference",
            header: "Écart",
            align: "right",
            render: (s) =>
              s.difference != null ? (
                <span className={s.difference === 0 ? undefined : "field-error"}>
                  <MoneyDisplay amount={s.difference} />
                </span>
              ) : (
                "—"
              ),
          },
        ]}
        rowActions={
          canWrite
            ? (s) =>
                s.status === "OPEN" ? (
                  <button className="btn-link" onClick={() => setClosing(s)}>
                    Clôturer
                  </button>
                ) : null
            : undefined
        }
      />

      <Modal title="Ouvrir une session de caisse" open={opening} onClose={() => setOpening(false)}>
        <CrudForm
          fields={[
            {
              name: "cashRegisterId",
              label: "Caisse",
              type: "select",
              required: true,
              options: (registers.data?.results ?? []).map((r) => ({ value: r.id, label: r.name })),
            },
            {
              name: "coffreId",
              label: "Coffre (fond de caisse)",
              type: "select",
              required: true,
              options: (coffres.data?.results ?? []).map((c) => ({ value: c.id, label: c.name })),
            },
            { name: "initialFloat", label: "Fond de caisse (Ar)", type: "money" },
          ]}
          submitting={openMut.isPending}
          submitLabel="Ouvrir"
          onSubmit={submitOpen}
          onCancel={() => setOpening(false)}
        />
      </Modal>

      <Modal
        title={`Clôturer — ${closing ? registerName(closing.cashRegister) : ""}`}
        open={closing !== null}
        onClose={() => setClosing(null)}
      >
        <p className="muted">Comptez les espèces en caisse. L'écart est calculé par le serveur (RG-C4).</p>
        <CrudForm
          fields={[{ name: "countedAmount", label: "Espèces comptées (Ar)", type: "money", required: true }]}
          submitting={closeMut.isPending}
          submitLabel="Clôturer"
          onSubmit={submitClose}
          onCancel={() => setClosing(null)}
        />
      </Modal>
    </section>
  );
}

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}
