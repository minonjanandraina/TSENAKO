// Comptabilité (§13.10) — **lecture** : les écritures sont générées automatiquement par le
// serveur depuis les documents validés (partie double, PCG 2005, pas de TVA). Seules la
// création et la clôture de période sont des écritures (OWNER, RG-K4).
import { api } from "./api";

export interface GlAccount {
  id: number;
  uuid: string;
  code: string;
  name: string;
  glAccountType: string | null;
  description: string | null;
  isBase: boolean;
  isActive: boolean;
  isDeleted?: boolean;
}

export interface GlEntryLine {
  id: number;
  uuid: string;
  glEntry: number;
  glAccount: number;
  debit: number;
  credit: number;
}

export interface GlEntry {
  id: number;
  uuid: string;
  reference: string | null;
  entryDate: string;
  postingDate: string | null;
  sourceType: string | null;
  sourceId: number | null;
  note: string | null;
  transactionType: number | null;
  accountingPeriod: number;
  lines: GlEntryLine[];
}

export type PeriodStatus = "OPEN" | "CLOSED";

export interface AccountingPeriod {
  id: number;
  uuid: string;
  name: string;
  startDate: string;
  endDate: string;
  status: PeriodStatus;
  closedAt: string | null;
}

export interface TrialBalanceRow {
  code: string;
  name: string;
  type: string | null;
  debit: number;
  credit: number;
  balance: number;
}

export interface TrialBalance {
  results: TrialBalanceRow[];
  totalDebit: number;
  totalCredit: number;
}

export const accounting = {
  accounts: () => api.get<{ results: GlAccount[] }>("/gl-accounts"),
  entries: () => api.get<{ results: GlEntry[] }>("/gl-entries"),
  trialBalance: (params?: { from?: string; to?: string }) =>
    api.get<TrialBalance>("/accounting/trial-balance", params),
  periods: {
    list: () => api.get<{ results: AccountingPeriod[] }>("/accounting-periods"),
    create: (body: { name: string; startDate: string; endDate: string }) =>
      api.post<AccountingPeriod>("/accounting-periods", body),
    close: (id: number) => api.post<AccountingPeriod>(`/accounting-periods/${id}/close`, {}),
  },
};
