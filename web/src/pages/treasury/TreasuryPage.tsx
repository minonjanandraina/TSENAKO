import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { can, usePrivileges } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { parseAriary } from "@/lib/money";
import { today } from "@/lib/resources";
import { useToast } from "@/lib/toast";
import {
  type CapitalInjection,
  type CashReport,
  type CoffreMode,
  type CreateInjectionInput,
  type InjectionType,
  MODE_LABEL,
  treasury,
} from "@/lib/treasury";

type CoffreRow = CashReport["coffres"][number];
type SessionRow = CashReport["sessions"][number];

const INJECTION_LABEL: Record<InjectionType, string> = {
  OWNER_EQUITY: "Fonds propre",
  BANK_LOAN: "Prêt bancaire",
};

/** Trésorerie (§13.7 / `/reports/cash`) : soldes coffre par mode, écarts des sessions de
 *  caisse, apports de capital (RG-C7). Les soldes viennent du serveur (Σ ledger, entiers). */
export function TreasuryPage() {
  const privileges = usePrivileges();
  const isOwner = can(privileges, "capital.manage");

  const report = useQuery({ queryKey: ["cash-report"], queryFn: () => treasury.cashReport() });
  const injections = useQuery({
    queryKey: ["capital-injections"],
    queryFn: () => treasury.injections.list(),
  });
  const [injecting, setInjecting] = useState(false);

  const coffres = report.data?.coffres ?? [];
  const sum = (k: "cash" | "mobileMoney" | "bank") => coffres.reduce((s, c) => s + c[k], 0);
  const total = sum("cash") + sum("mobileMoney") + sum("bank");

  return (
    <section>
      <div className="page-header">
        <h1>Trésorerie</h1>
        {isOwner && <button onClick={() => setInjecting(true)}>Nouvel apport</button>}
      </div>

      {report.data && (
        <div className="tiles">
          <div className="tile">
            <div className="tile-label">Total coffres</div>
            <div className="tile-value">
              <MoneyDisplay amount={total} />
            </div>
          </div>
          <div className="tile">
            <div className="tile-label">Espèces</div>
            <div className="tile-value">
              <MoneyDisplay amount={sum("cash")} />
            </div>
          </div>
          <div className="tile">
            <div className="tile-label">Mobile money</div>
            <div className="tile-value">
              <MoneyDisplay amount={sum("mobileMoney")} />
            </div>
          </div>
          <div className="tile">
            <div className="tile-label">Banque</div>
            <div className="tile-value">
              <MoneyDisplay amount={sum("bank")} />
            </div>
          </div>
          <div className="tile">
            <div className="tile-label">Écarts de caisse cumulés</div>
            <div className={`tile-value${report.data.totalDifference < 0 ? " field-error" : ""}`}>
              <MoneyDisplay amount={report.data.totalDifference} />
            </div>
          </div>
        </div>
      )}

      <div className="doc-section">
        <h2>Soldes par coffre</h2>
        <DataTable<CoffreRow>
          rows={report.data?.coffres}
          isLoading={report.isLoading}
          error={report.error}
          emptyLabel="Aucun coffre actif."
          columns={[
            { key: "name", header: "Coffre" },
            {
              key: "cash",
              header: "Espèces",
              align: "right",
              render: (c) => <MoneyDisplay amount={c.cash} />,
            },
            {
              key: "mobileMoney",
              header: "Mobile money",
              align: "right",
              render: (c) => <MoneyDisplay amount={c.mobileMoney} />,
            },
            {
              key: "bank",
              header: "Banque",
              align: "right",
              render: (c) => <MoneyDisplay amount={c.bank} />,
            },
            {
              key: "total",
              header: "Total",
              align: "right",
              render: (c) => (
                <strong>
                  <MoneyDisplay amount={c.cash + c.mobileMoney + c.bank} />
                </strong>
              ),
            },
          ]}
        />
      </div>

      <div className="doc-section">
        <h2>Sessions de caisse</h2>
        <DataTable<SessionRow>
          rows={report.data?.sessions}
          isLoading={report.isLoading}
          emptyLabel="Aucune session."
          columns={[
            { key: "id", header: "Session", render: (s) => `#${s.id}` },
            { key: "status", header: "Statut", render: (s) => <StatusBadge status={s.status} /> },
            {
              key: "theoretical",
              header: "Théorique",
              align: "right",
              render: (s) =>
                s.theoretical != null ? <MoneyDisplay amount={s.theoretical} /> : "—",
            },
            {
              key: "counted",
              header: "Compté",
              align: "right",
              render: (s) => (s.counted != null ? <MoneyDisplay amount={s.counted} /> : "—"),
            },
            {
              key: "difference",
              header: "Écart",
              align: "right",
              render: (s) => (s.difference != null ? <MoneyDisplay amount={s.difference} /> : "—"),
            },
          ]}
        />
      </div>

      <div className="doc-section">
        <h2>Apports de capital</h2>
        <DataTable<CapitalInjection>
          rows={injections.data?.results}
          isLoading={injections.isLoading}
          error={injections.error}
          emptyLabel="Aucun apport."
          columns={[
            { key: "injectionDate", header: "Date" },
            { key: "type", header: "Type", render: (i) => INJECTION_LABEL[i.type] ?? i.type },
            { key: "sourceName", header: "Origine", render: (i) => i.sourceName ?? "—" },
            { key: "mode", header: "Mode", render: (i) => MODE_LABEL[i.mode] ?? i.mode },
            { key: "reference", header: "Référence", render: (i) => i.reference ?? "—" },
            {
              key: "amount",
              header: "Montant",
              align: "right",
              render: (i) => <MoneyDisplay amount={i.amount} />,
            },
          ]}
        />
      </div>

      {injecting && <InjectionDialog onClose={() => setInjecting(false)} />}
    </section>
  );
}

/** Apport (PRO) : entrée coffre `CAPITAL` ; un prêt génère son échéancier (RG-C7, RG-M10). */
function InjectionDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [type, setType] = useState<InjectionType>("OWNER_EQUITY");
  const [amount, setAmount] = useState(0);
  const [mode, setMode] = useState<CoffreMode>("CASH");
  const [sourceName, setSourceName] = useState("");
  const [reference, setReference] = useState("");
  const [injectionDate, setInjectionDate] = useState(today());
  const [interestRate, setInterestRate] = useState("");
  const [durationMonths, setDurationMonths] = useState("");
  const [firstDueDate, setFirstDueDate] = useState("");

  const create = useMutation({
    mutationFn: (body: CreateInjectionInput) => treasury.injections.create(body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["capital-injections"] });
      void qc.invalidateQueries({ queryKey: ["cash-report"] });
      toast.success("Apport enregistré.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const isLoan = type === "BANK_LOAN";

  function submit() {
    if (amount <= 0) return toast.error("Montant strictement positif attendu.");
    const body: CreateInjectionInput = { type, amount, mode, injectionDate };
    if (sourceName.trim()) body.sourceName = sourceName.trim();
    if (reference.trim()) body.reference = reference.trim();
    if (isLoan) {
      const months = Number(durationMonths);
      if (!Number.isInteger(months) || months <= 0)
        return toast.error("Prêt : durée en mois obligatoire (RG-M10).");
      if (!firstDueDate)
        return toast.error("Prêt : date de première échéance obligatoire (RG-C7).");
      body.loanPrincipal = amount;
      body.durationMonths = months;
      body.firstDueDate = firstDueDate;
      const rate = Number(interestRate.replace(",", "."));
      if (interestRate.trim() && Number.isFinite(rate)) body.interestRate = rate;
    }
    create.mutate(body);
  }

  return (
    <Modal title="Nouvel apport de capital" open onClose={onClose}>
      <div className="crud-form">
        <div className="field">
          <span className="field-label">Type</span>
          <div className="segmented" role="group" aria-label="Type d'apport">
            {(["OWNER_EQUITY", "BANK_LOAN"] as const).map((t) => (
              <button
                key={t}
                type="button"
                className={type === t ? "seg active" : "seg"}
                aria-pressed={type === t}
                onClick={() => setType(t)}
              >
                {INJECTION_LABEL[t]}
              </button>
            ))}
          </div>
        </div>
        <label className="field">
          <span className="field-label">
            Montant (Ar)<span className="req"> *</span>
          </span>
          <input
            type="text"
            inputMode="numeric"
            value={amount || ""}
            onChange={(e) => setAmount(parseAriary(e.target.value))}
          />
        </label>
        <label className="field">
          <span className="field-label">Mode (coffre)</span>
          <select value={mode} onChange={(e) => setMode(e.target.value as CoffreMode)}>
            <option value="CASH">Espèces</option>
            <option value="MOBILE_MONEY">Mobile money</option>
            <option value="BANK">Banque</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">Origine</span>
          <input
            type="text"
            placeholder={isLoan ? "ex. BNI Madagascar" : "ex. Propriétaire"}
            value={sourceName}
            onChange={(e) => setSourceName(e.target.value)}
          />
        </label>
        <label className="field">
          <span className="field-label">Référence</span>
          <input type="text" value={reference} onChange={(e) => setReference(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">Date</span>
          <input
            type="date"
            value={injectionDate}
            onChange={(e) => setInjectionDate(e.target.value)}
          />
        </label>
        {isLoan && (
          <>
            <label className="field">
              <span className="field-label">Taux annuel (%)</span>
              <input
                type="text"
                inputMode="decimal"
                value={interestRate}
                onChange={(e) => setInterestRate(e.target.value)}
              />
            </label>
            <label className="field">
              <span className="field-label">
                Durée (mois)<span className="req"> *</span>
              </span>
              <input
                type="text"
                inputMode="numeric"
                value={durationMonths}
                onChange={(e) => setDurationMonths(e.target.value)}
              />
            </label>
            <label className="field">
              <span className="field-label">
                Première échéance<span className="req"> *</span>
              </span>
              <input
                type="date"
                value={firstDueDate}
                onChange={(e) => setFirstDueDate(e.target.value)}
              />
            </label>
            <p className="field-help">
              L'échéancier est calculé par le serveur (capital = montant de l'apport).
            </p>
          </>
        )}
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
            {create.isPending ? "Enregistrement…" : "Enregistrer"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
