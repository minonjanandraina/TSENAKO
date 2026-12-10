import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { can, usePrivileges, useSession } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { parseAriary } from "@/lib/money";
import { pos } from "@/lib/pos";
import { today } from "@/lib/resources";
import { useToast } from "@/lib/toast";
import {
  type CashMode,
  type CreateExpenseInput,
  type Expense,
  type ExpenseSource,
  MODE_LABEL,
  SOURCE_LABEL,
  expenseCategories,
  proofPath,
  treasury,
} from "@/lib/treasury";
import { uuidv4 } from "@/lib/uuid";

const DEFAULT_PROOF_MIN = 50_000; // RG-D5, surchargé par CompanySetting EXPENSE_PROOF_MIN_AMOUNT

type StatusFilter = "" | "PENDING" | "APPROVED";

/** Dépenses (§13.7, RG-D1…D5) : saisie (caisse / coffre / hors caisse), justificatif,
 *  validation des dépenses au-delà du seuil de la catégorie (`PENDING` → `approve`). */
export function ExpensesPage() {
  const navigate = useNavigate();
  const privileges = usePrivileges();
  const canCreate = can(privileges, "expense.create");
  const canApprove = can(privileges, "expense.approve");
  const toast = useToast();

  // Filtre porté par l'URL (`/expenses?status=PENDING`) : cible des notifications EXPENSE_PENDING.
  const [params, setParams] = useSearchParams();
  const raw = params.get("status");
  const status: StatusFilter = raw === "PENDING" || raw === "APPROVED" ? raw : "";
  const setStatus = (value: StatusFilter) =>
    setParams(
      (p) => {
        if (value) p.set("status", value);
        else p.delete("status");
        return p;
      },
      { replace: true },
    );
  const list = useQuery({
    queryKey: ["expenses", status],
    queryFn: () => treasury.expenses.list(status ? { status } : undefined),
  });
  const categories = useList(expenseCategories, { page: 1 });
  const categoryName = (id: number) =>
    categories.data?.results.find((c) => c.id === id)?.name ?? `#${id}`;

  const [creating, setCreating] = useState(false);
  const [approving, setApproving] = useState<Expense | null>(null);
  const [proofFor, setProofFor] = useState<Expense | null>(null);

  async function viewProof(e: Expense) {
    try {
      const blob = await treasury.expenses.proof(e.uuid);
      window.open(URL.createObjectURL(blob), "_blank", "noopener");
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <section>
      <div className="page-header">
        <h1>Dépenses</h1>
        <div className="row-inline">
          <button className="btn-secondary" onClick={() => navigate("/expense-categories")}>
            Catégories
          </button>
          {canCreate && <button onClick={() => setCreating(true)}>Nouvelle dépense</button>}
        </div>
      </div>

      <div
        className="segmented"
        role="group"
        aria-label="Filtre statut"
        style={{ marginBottom: 12 }}
      >
        {(
          [
            { value: "", label: "Toutes" },
            { value: "PENDING", label: "À valider" },
            { value: "APPROVED", label: "Validées" },
          ] as const
        ).map((o) => (
          <button
            key={o.value}
            type="button"
            className={status === o.value ? "seg active" : "seg"}
            aria-pressed={status === o.value}
            onClick={() => setStatus(o.value)}
          >
            {o.label}
          </button>
        ))}
      </div>

      <DataTable<Expense>
        rows={list.data?.results}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel="Aucune dépense."
        columns={[
          { key: "expenseDate", header: "Date" },
          { key: "category", header: "Catégorie", render: (e) => categoryName(e.category) },
          { key: "description", header: "Libellé", render: (e) => e.description ?? "—" },
          {
            key: "source",
            header: "Source",
            render: (e) => `${SOURCE_LABEL[e.source]} · ${MODE_LABEL[e.mode] ?? e.mode}`,
          },
          { key: "status", header: "Statut", render: (e) => <StatusBadge status={e.status} /> },
          {
            key: "amount",
            header: "Montant",
            align: "right",
            render: (e) => <MoneyDisplay amount={e.amount} />,
          },
        ]}
        rowActions={(e) => (
          <>
            {e.status === "PENDING" && canApprove && (
              <button className="btn-link" onClick={() => setApproving(e)}>
                Valider
              </button>
            )}
            {e.justificationPhoto && (
              <button className="btn-link" onClick={() => void viewProof(e)}>
                Justificatif
              </button>
            )}
            {canCreate && (
              <button className="btn-link" onClick={() => setProofFor(e)}>
                {e.justificationPhoto ? "Remplacer" : "Joindre"}
              </button>
            )}
          </>
        )}
      />

      {creating && <NewExpenseDialog onClose={() => setCreating(false)} />}
      {approving && <ApproveDialog expense={approving} onClose={() => setApproving(null)} />}
      {proofFor && <ProofDialog expense={proofFor} onClose={() => setProofFor(null)} />}
    </section>
  );
}

/** Sélecteurs de session de caisse ouverte / coffre, selon la source du décaissement (RG-D2). */
function useTreasuryTargets() {
  const sessions = useQuery({ queryKey: ["cash-sessions"], queryFn: () => pos.sessions.list() });
  const coffres = useQuery({ queryKey: ["coffres"], queryFn: () => pos.coffres() });
  return {
    openSessions: (sessions.data?.results ?? []).filter((s) => s.status === "OPEN"),
    coffres: coffres.data?.results ?? [],
  };
}

function NewExpenseDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const settings = useSession((s) => s.context?.settings);
  const proofMin = Number(settings?.EXPENSE_PROOF_MIN_AMOUNT) || DEFAULT_PROOF_MIN;
  const categories = useList(expenseCategories, { page: 1 });
  const activeCategories = (categories.data?.results ?? []).filter((c) => c.isActive);
  const { openSessions, coffres } = useTreasuryTargets();

  const [categoryId, setCategoryId] = useState<number | "">("");
  const [amount, setAmount] = useState(0);
  const [source, setSource] = useState<ExpenseSource>("COFFRE");
  const [mode, setMode] = useState<CashMode>("CASH");
  const [sessionId, setSessionId] = useState<number | "">("");
  const [coffreId, setCoffreId] = useState<number | "">("");
  const [expenseDate, setExpenseDate] = useState(today());
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uuid] = useState(uuidv4); // stable : un nouvel essai reste idempotent (§13.1)

  const category = activeCategories.find((c) => c.id === categoryId);
  const willBePending = category?.approvalThreshold != null && amount > category.approvalThreshold;
  const proofRequired = amount >= proofMin;

  const save = useMutation({
    mutationFn: async (body: CreateExpenseInput) => {
      const expense = await treasury.expenses.create(body);
      if (file) {
        try {
          await treasury.expenses.uploadProof(expense.uuid, file);
        } catch {
          toast.error(
            "Dépense enregistrée, mais le justificatif n'a pas pu être envoyé : joignez-le depuis la liste.",
          );
        }
      }
      return expense;
    },
    onSuccess: (e) => {
      void qc.invalidateQueries({ queryKey: ["expenses"] });
      void qc.invalidateQueries({ queryKey: ["cash-report"] });
      toast.success(
        e.status === "PENDING"
          ? "Dépense enregistrée — à valider (RG-D3)."
          : "Dépense enregistrée.",
      );
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function submit() {
    if (!categoryId) return toast.error("Catégorie obligatoire.");
    if (amount <= 0) return toast.error("Montant strictement positif attendu.");
    if (proofRequired && !file)
      return toast.error(`Justificatif obligatoire à partir de ${proofMin} Ar (RG-D5).`);
    if (source === "CASH_REGISTER" && !sessionId && !willBePending)
      return toast.error("Dépense en caisse : session ouverte obligatoire (RG-D2).");
    if (source === "COFFRE" && !coffreId && !willBePending)
      return toast.error("Dépense au coffre : coffre obligatoire (RG-D2).");
    const body: CreateExpenseInput = {
      uuid,
      categoryId: Number(categoryId),
      amount,
      source,
      mode,
      expenseDate,
    };
    if (description.trim()) body.description = description.trim();
    if (file) body.justificationPhoto = proofPath(uuid);
    if (source === "CASH_REGISTER" && sessionId) body.sessionId = Number(sessionId);
    if (source === "COFFRE" && coffreId) body.coffreId = Number(coffreId);
    save.mutate(body);
  }

  return (
    <Modal title="Nouvelle dépense" open onClose={onClose}>
      <div className="crud-form">
        <label className="field">
          <span className="field-label">
            Catégorie<span className="req"> *</span>
          </span>
          <select
            value={categoryId}
            onChange={(e) => setCategoryId(e.target.value ? Number(e.target.value) : "")}
          >
            <option value="">—</option>
            {activeCategories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          {!categories.isLoading && activeCategories.length === 0 && (
            <span className="field-help">Aucune catégorie : créez-en une (propriétaire).</span>
          )}
        </label>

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
          {willBePending && (
            <span className="field-help">
              Au-delà du seuil de la catégorie ({category?.approvalThreshold} Ar) : la dépense sera
              à valider par un responsable, sans décaissement immédiat (RG-D3).
            </span>
          )}
        </label>

        <div className="field">
          <span className="field-label">Source</span>
          <div className="segmented" role="group" aria-label="Source">
            {(["COFFRE", "CASH_REGISTER", "OFF"] as const).map((s) => (
              <button
                key={s}
                type="button"
                className={source === s ? "seg active" : "seg"}
                aria-pressed={source === s}
                onClick={() => setSource(s)}
              >
                {SOURCE_LABEL[s]}
              </button>
            ))}
          </div>
        </div>

        {source === "CASH_REGISTER" && (
          <label className="field">
            <span className="field-label">Session de caisse</span>
            <select
              value={sessionId}
              onChange={(e) => setSessionId(e.target.value ? Number(e.target.value) : "")}
            >
              <option value="">—</option>
              {openSessions.map((s) => (
                <option key={s.id} value={s.id}>
                  Session #{s.id}
                </option>
              ))}
            </select>
            {openSessions.length === 0 && (
              <span className="field-help">Aucune session ouverte.</span>
            )}
          </label>
        )}
        {source === "COFFRE" && (
          <label className="field">
            <span className="field-label">Coffre</span>
            <select
              value={coffreId}
              onChange={(e) => setCoffreId(e.target.value ? Number(e.target.value) : "")}
            >
              <option value="">—</option>
              {coffres.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {source !== "OFF" && (
          <label className="field">
            <span className="field-label">Moyen</span>
            <select value={mode} onChange={(e) => setMode(e.target.value as CashMode)}>
              <option value="CASH">Espèces</option>
              <option value="MOBILE_MONEY">Mobile money</option>
            </select>
          </label>
        )}

        <label className="field">
          <span className="field-label">Date</span>
          <input type="date" value={expenseDate} onChange={(e) => setExpenseDate(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">Libellé</span>
          <input type="text" value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">
            Justificatif (photo){proofRequired && <span className="req"> *</span>}
          </span>
          <input
            type="file"
            accept="image/*,application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <span className="field-help">Obligatoire à partir de {proofMin} Ar (RG-D5).</span>
        </label>

        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={save.isPending}
          >
            Annuler
          </button>
          <button type="button" onClick={submit} disabled={save.isPending}>
            {save.isPending ? "Enregistrement…" : "Enregistrer"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** Validation d'une dépense PENDING : décaisse sa source (RG-D3) — session / coffre à préciser. */
function ApproveDialog({ expense, onClose }: { expense: Expense; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { openSessions, coffres } = useTreasuryTargets();
  const [target, setTarget] = useState<number | "">("");

  const approve = useMutation({
    mutationFn: () =>
      treasury.expenses.approve(
        expense.id,
        expense.source === "CASH_REGISTER"
          ? { sessionId: Number(target) }
          : expense.source === "COFFRE"
            ? { coffreId: Number(target) }
            : {},
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["expenses"] });
      void qc.invalidateQueries({ queryKey: ["cash-report"] });
      toast.success("Dépense validée.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const needsTarget = expense.source !== "OFF";
  const options =
    expense.source === "CASH_REGISTER"
      ? openSessions.map((s) => ({ value: s.id, label: `Session #${s.id}` }))
      : coffres.map((c) => ({ value: c.id, label: c.name }));

  return (
    <Modal title={`Valider la dépense — ${expense.amount} Ar`} open onClose={onClose}>
      <div className="crud-form">
        <p className="muted">
          La validation décaisse la dépense ({SOURCE_LABEL[expense.source]}) ; solde insuffisant ⇒
          refus (RG-C5).
        </p>
        {needsTarget && (
          <label className="field">
            <span className="field-label">
              {expense.source === "CASH_REGISTER" ? "Session de caisse" : "Coffre"}
              <span className="req"> *</span>
            </span>
            <select
              value={target}
              onChange={(e) => setTarget(e.target.value ? Number(e.target.value) : "")}
            >
              <option value="">—</option>
              {options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={approve.isPending}
          >
            Annuler
          </button>
          <button
            type="button"
            onClick={() => approve.mutate()}
            disabled={approve.isPending || (needsTarget && !target)}
          >
            {approve.isPending ? "Validation…" : "Valider"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** Envoi / remplacement du justificatif (`PUT /media/expense/{uuid}`, RG-D5). */
function ProofDialog({ expense, onClose }: { expense: Expense; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const upload = useMutation({
    mutationFn: () => treasury.expenses.uploadProof(expense.uuid, file as File),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["expenses"] });
      toast.success("Justificatif envoyé.");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Modal title="Justificatif de dépense" open onClose={onClose}>
      <div className="crud-form">
        <label className="field">
          <span className="field-label">Fichier (photo ou PDF)</span>
          <input
            type="file"
            accept="image/*,application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          {expense.justificationPhoto && (
            <span className="field-help">Remplace le justificatif existant.</span>
          )}
        </label>
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={upload.isPending}
          >
            Annuler
          </button>
          <button
            type="button"
            onClick={() => upload.mutate()}
            disabled={!file || upload.isPending}
          >
            {upload.isPending ? "Envoi…" : "Envoyer"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
