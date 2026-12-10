import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState } from "react";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import {
  type AccountingPeriod,
  type GlAccount,
  type TrialBalanceRow,
  accounting,
} from "@/lib/accounting";
import { errorMessage } from "@/lib/errors";
import { useToast } from "@/lib/toast";

type Tab = "balance" | "journal" | "accounts" | "periods";

const TABS: { value: Tab; label: string }[] = [
  { value: "balance", label: "Balance" },
  { value: "journal", label: "Journal" },
  { value: "accounts", label: "Plan de comptes" },
  { value: "periods", label: "Périodes" },
];

/** Comptabilité (§13.10) en **lecture** : écritures générées automatiquement par le serveur
 *  (partie double, PCG 2005). Seules la création / clôture de période sont des actions (OWNER). */
export function AccountingPage() {
  const [tab, setTab] = useState<Tab>("balance");

  return (
    <section>
      <div className="page-header">
        <h1>Comptabilité</h1>
      </div>
      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.value}
            role="tab"
            aria-selected={tab === t.value}
            className={tab === t.value ? "tab active" : "tab"}
            onClick={() => setTab(t.value)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "balance" && <BalanceTab />}
      {tab === "journal" && <JournalTab />}
      {tab === "accounts" && <AccountsTab />}
      {tab === "periods" && <PeriodsTab />}
    </section>
  );
}

function BalanceTab() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const tb = useQuery({
    queryKey: ["trial-balance", from, to],
    queryFn: () => accounting.trialBalance({ from: from || undefined, to: to || undefined }),
  });
  const balanced = tb.data ? tb.data.totalDebit === tb.data.totalCredit : true;

  return (
    <>
      <div className="row-inline" style={{ marginBottom: 12, maxWidth: 480 }}>
        <label className="field">
          <span className="field-label">Du</span>
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">Au</span>
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>
      <DataTable<TrialBalanceRow>
        rows={tb.data?.results}
        isLoading={tb.isLoading}
        error={tb.error}
        rowKey={(r) => r.code}
        emptyLabel="Aucune écriture sur la période."
        columns={[
          { key: "code", header: "Compte" },
          { key: "name", header: "Intitulé" },
          {
            key: "debit",
            header: "Débit",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.debit} />,
          },
          {
            key: "credit",
            header: "Crédit",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.credit} />,
          },
          {
            key: "balance",
            header: "Solde",
            align: "right",
            render: (r) => <MoneyDisplay amount={r.balance} />,
          },
        ]}
      />
      {tb.data && (
        <>
          <div className="pos-total">
            <span>Σ débit</span>
            <strong>
              <MoneyDisplay amount={tb.data.totalDebit} />
            </strong>
          </div>
          <div className="pos-total">
            <span>Σ crédit</span>
            <strong>
              <MoneyDisplay amount={tb.data.totalCredit} />
            </strong>
          </div>
          <p className={balanced ? "muted" : "field-error"} role="status">
            {balanced
              ? "Balance équilibrée : Σ débit = Σ crédit (RG-K1)."
              : "Balance déséquilibrée : Σ débit ≠ Σ crédit — à signaler (RG-K1)."}
          </p>
        </>
      )}
    </>
  );
}

function useAccountMap() {
  const accounts = useQuery({ queryKey: ["gl-accounts"], queryFn: () => accounting.accounts() });
  const byId = new Map((accounts.data?.results ?? []).map((a) => [a.id, a]));
  return (id: number) => {
    const a = byId.get(id);
    return a ? `${a.code} — ${a.name}` : `#${id}`;
  };
}

function JournalTab() {
  const entries = useQuery({ queryKey: ["gl-entries"], queryFn: () => accounting.entries() });
  const accountLabel = useAccountMap();

  if (entries.error)
    return (
      <div className="error-banner" role="alert">
        {errorMessage(entries.error)}
      </div>
    );
  if (entries.isLoading) return <p>Chargement…</p>;
  const rows = entries.data?.results ?? [];
  if (rows.length === 0) return <p className="muted">Aucune écriture.</p>;

  return (
    <>
      <p className="muted">200 dernières écritures, générées depuis les documents validés.</p>
      <table className="data-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Pièce</th>
            <th>Compte</th>
            <th className="col-right">Débit</th>
            <th className="col-right">Crédit</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => (
            <Fragment key={e.id}>
              {e.lines.map((l, i) => (
                <tr key={l.id}>
                  <td>{i === 0 ? e.entryDate : ""}</td>
                  <td>
                    {i === 0 ? (
                      <>
                        {e.reference ?? `#${e.id}`}
                        {e.sourceType && <span className="muted"> · {e.sourceType}</span>}
                      </>
                    ) : (
                      ""
                    )}
                  </td>
                  <td>{accountLabel(l.glAccount)}</td>
                  <td className="col-right">{l.debit ? <MoneyDisplay amount={l.debit} /> : ""}</td>
                  <td className="col-right">
                    {l.credit ? <MoneyDisplay amount={l.credit} /> : ""}
                  </td>
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </>
  );
}

function AccountsTab() {
  const accounts = useQuery({ queryKey: ["gl-accounts"], queryFn: () => accounting.accounts() });
  const [search, setSearch] = useState("");
  const rows = (accounts.data?.results ?? [])
    .filter((a) => !a.isDeleted)
    .filter((a) =>
      search.trim()
        ? `${a.code} ${a.name}`.toLowerCase().includes(search.trim().toLowerCase())
        : true,
    )
    .sort((a, b) => a.code.localeCompare(b.code));

  return (
    <>
      <input
        className="search"
        type="search"
        placeholder="Rechercher un compte…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        style={{ marginBottom: 12 }}
      />
      <DataTable<GlAccount>
        rows={accounts.data ? rows : undefined}
        isLoading={accounts.isLoading}
        error={accounts.error}
        emptyLabel="Aucun compte."
        columns={[
          { key: "code", header: "Code" },
          { key: "name", header: "Intitulé" },
          { key: "glAccountType", header: "Type", render: (a) => a.glAccountType ?? "—" },
          { key: "isBase", header: "Base PCG", render: (a) => (a.isBase ? "Oui" : "—") },
          { key: "isActive", header: "Actif", render: (a) => (a.isActive ? "Oui" : "Non") },
        ]}
      />
    </>
  );
}

function PeriodsTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const privileges = usePrivileges();
  const isOwner = can(privileges, "accounting.close");
  const periods = useQuery({
    queryKey: ["accounting-periods"],
    queryFn: () => accounting.periods.list(),
  });
  const [creating, setCreating] = useState(false);
  const [closing, setClosing] = useState<AccountingPeriod | null>(null);

  const close = useMutation({
    mutationFn: (id: number) => accounting.periods.close(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["accounting-periods"] });
      toast.success("Période clôturée.");
      setClosing(null);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <>
      {isOwner && (
        <div className="doc-actions">
          <button onClick={() => setCreating(true)}>Nouvelle période</button>
        </div>
      )}
      <DataTable<AccountingPeriod>
        rows={periods.data?.results}
        isLoading={periods.isLoading}
        error={periods.error}
        emptyLabel="Aucune période : les écritures sont différées tant qu'aucune période n'est ouverte (RG-K6)."
        columns={[
          { key: "name", header: "Période" },
          { key: "startDate", header: "Début" },
          { key: "endDate", header: "Fin" },
          { key: "status", header: "Statut", render: (p) => <StatusBadge status={p.status} /> },
          {
            key: "closedAt",
            header: "Clôturée le",
            render: (p) => p.closedAt?.slice(0, 10) ?? "—",
          },
        ]}
        rowActions={(p) =>
          p.status === "OPEN" && isOwner ? (
            <button className="btn-link btn-danger" onClick={() => setClosing(p)}>
              Clôturer
            </button>
          ) : null
        }
      />

      {creating && <NewPeriodDialog onClose={() => setCreating(false)} />}
      {closing && (
        <Modal title={`Clôturer ${closing.name}`} open onClose={() => setClosing(null)}>
          <p>
            Une période clôturée n'accepte plus aucune écriture ; toute correction passera par une
            extourne (RG-K4). Cette action est définitive.
          </p>
          <div className="form-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setClosing(null)}
              disabled={close.isPending}
            >
              Annuler
            </button>
            <button
              type="button"
              onClick={() => close.mutate(closing.id)}
              disabled={close.isPending}
            >
              {close.isPending ? "Clôture…" : "Confirmer la clôture"}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}

function NewPeriodDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const create = useMutation({
    mutationFn: () => accounting.periods.create({ name: name.trim(), startDate, endDate }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["accounting-periods"] });
      toast.success("Période ouverte.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function submit() {
    if (!name.trim() || !startDate || !endDate)
      return toast.error("Nom, début et fin obligatoires.");
    if (endDate < startDate) return toast.error("La fin doit suivre le début.");
    create.mutate();
  }

  return (
    <Modal title="Nouvelle période comptable" open onClose={onClose}>
      <div className="crud-form">
        <label className="field">
          <span className="field-label">
            Nom<span className="req"> *</span>
          </span>
          <input
            type="text"
            placeholder="ex. Exercice 2027"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="field">
          <span className="field-label">
            Début<span className="req"> *</span>
          </span>
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">
            Fin<span className="req"> *</span>
          </span>
          <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
        </label>
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={create.isPending}
          >
            Annuler
          </button>
          <button type="button" onClick={submit} disabled={create.isPending}>
            {create.isPending ? "Ouverture…" : "Ouvrir la période"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
