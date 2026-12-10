// Domaine Dépenses & trésorerie (§13.7). Les dépenses et apports décaissent / encaissent via le
// serveur (CashOperation / CoffreOperation, ledgers en ajout seul) ; le web ne calcule aucun solde.
import { api } from "./api";
import { createResource, type Entity } from "./crud";

export interface ExpenseCategory extends Entity {
  name: string;
  company: number;
  glAccountCode: string | null;
  monthlyBudget: number | null; // RG-D4 (Ar)
  approvalThreshold: number | null; // RG-D3 (Ar) : au-delà → PENDING
  isActive: boolean;
}

export const expenseCategories = createResource<ExpenseCategory>("/expense-categories");

export type ExpenseSource = "CASH_REGISTER" | "COFFRE" | "OFF";
export type ExpenseStatus = "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
export type CashMode = "CASH" | "MOBILE_MONEY" | "CARD";

export const SOURCE_LABEL: Record<ExpenseSource, string> = {
  CASH_REGISTER: "Caisse",
  COFFRE: "Coffre",
  OFF: "Hors caisse",
};

export const MODE_LABEL: Record<string, string> = {
  CASH: "Espèces",
  MOBILE_MONEY: "Mobile money",
  CARD: "Carte",
  BANK: "Banque",
};

export interface Expense {
  id: number;
  uuid: string;
  category: number;
  store: number | null;
  amount: number;
  mode: CashMode;
  source: ExpenseSource;
  cashSession: number | null;
  expenseDate: string;
  justificationPhoto: string | null;
  description: string | null;
  status: ExpenseStatus;
  approvedAt: string | null;
  approvedBy: number | null;
  updatedAt?: string;
}

export interface CreateExpenseInput {
  uuid: string;
  categoryId: number;
  amount: number;
  source: ExpenseSource;
  mode: CashMode;
  sessionId?: number;
  coffreId?: number;
  expenseDate?: string;
  description?: string;
  justificationPhoto?: string;
}

export type InjectionType = "OWNER_EQUITY" | "BANK_LOAN";
export type CoffreMode = "CASH" | "MOBILE_MONEY" | "BANK";

export interface CapitalInjection {
  id: number;
  uuid: string;
  type: InjectionType;
  amount: number;
  mode: CoffreMode;
  sourceName: string | null;
  reference: string | null;
  injectionDate: string;
  loanPrincipal: number | null;
  interestRate: number | null;
  durationMonths: number | null;
  firstDueDate: string | null;
  note: string | null;
}

export interface CreateInjectionInput {
  type: InjectionType;
  amount: number;
  mode: CoffreMode;
  sourceName?: string;
  reference?: string;
  injectionDate?: string;
  loanPrincipal?: number;
  interestRate?: number;
  durationMonths?: number;
  firstDueDate?: string;
}

export interface CashReport {
  sessions: {
    id: number;
    status: "OPEN" | "CLOSED";
    theoretical: number | null;
    counted: number | null;
    difference: number | null;
  }[];
  coffres: { id: number; name: string; cash: number; mobileMoney: number; bank: number }[];
  totalDifference: number;
}

/** Chemin du justificatif d'une dépense : stocké sur la dépense, fichier envoyé ensuite (RG-D5). */
export const proofPath = (uuid: string) => `expense/${uuid}`;

export const treasury = {
  expenses: {
    list: (params?: Record<string, string | number>) =>
      api.get<{ results: Expense[] }>("/expenses", params),
    create: (body: CreateExpenseInput) => api.post<Expense>("/expenses", body),
    approve: (id: number, body: { sessionId?: number; coffreId?: number }) =>
      api.post<Expense>(`/expenses/${id}/approve`, body),
    uploadProof: (uuid: string, file: File) =>
      api.upload<unknown>(`/media/expense/${uuid}`, "file", file),
    proof: (uuid: string) => api.blob(`/media/expense/${uuid}`),
  },
  injections: {
    list: () => api.get<{ results: CapitalInjection[] }>("/capital-injections"),
    create: (body: CreateInjectionInput) => api.post<CapitalInjection>("/capital-injections", body),
  },
  cashReport: () => api.get<CashReport>("/reports/cash"),
};
