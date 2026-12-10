// Rapports agrégés (§13.11) : lecture seule, calculés par le serveur (montants entiers, coût CMUP
// figé). Le web affiche et exporte ; il ne recalcule aucun agrégat.
import { api } from "./api";
import type { Receivables } from "./pos";
import type { Payables } from "./purchases";
import type { StockReport } from "./stock";
import type { CashReport } from "./treasury";

export interface Dashboard {
  date: string;
  sales: { count: number; total: number; margin: number };
  cash: { openSessions: number; registerCash: number; coffreCash: number };
  alerts: { lowStock: number; unreadNotifications: number };
}

export interface SalesReport {
  count: number;
  total: number;
  byStore: { storeId: number; storeName: string; count: number; total: number }[];
  bySeller: { sellerId: number; sellerName: string | null; count: number; total: number }[];
  byProduct: { productId: number; productName: string | null; quantity: number; total: number }[];
}

export interface MarginReport {
  totalRevenue: number;
  totalCost: number;
  totalMargin: number;
  byProduct: {
    productId: number;
    productName: string | null;
    revenue: number;
    cost: number;
    margin: number;
  }[];
}

export interface ExpensesReport {
  total: number;
  byCategory: {
    categoryId: number;
    name: string;
    total: number;
    monthlyBudget: number | null;
    overBudget: boolean;
  }[];
}

/** Les 7 rapports exportables (le tableau de bord n'a pas d'export). */
export type ReportName =
  "sales" | "margin" | "stock" | "cash" | "receivables" | "payables" | "expenses";

export interface ReportData {
  sales: SalesReport;
  margin: MarginReport;
  stock: StockReport;
  cash: CashReport;
  receivables: Receivables;
  payables: Payables;
  expenses: ExpensesReport;
}

/** Filtres acceptés par le serveur, par rapport (les autres paramètres seraient ignorés). */
export type ReportFilter = "from" | "to" | "storeId" | "productId" | "storageId" | "date";

export const REPORTS: { name: ReportName; label: string; filters: ReportFilter[] }[] = [
  { name: "sales", label: "Ventes", filters: ["from", "to", "storeId", "productId"] },
  { name: "margin", label: "Marge", filters: ["from", "to", "storeId"] },
  { name: "stock", label: "Stock valorisé", filters: ["storageId"] },
  { name: "cash", label: "Caisse", filters: [] },
  { name: "receivables", label: "Encours clients", filters: ["date"] },
  { name: "payables", label: "Dettes fournisseurs", filters: [] },
  { name: "expenses", label: "Dépenses / budget", filters: ["from", "to"] },
];

export type ReportParams = Partial<Record<ReportFilter, string>>;

export const reports = {
  dashboard: (date?: string) =>
    api.get<Dashboard>("/reports/dashboard", date ? { date } : undefined),
  get: <R extends ReportName>(name: R, params: ReportParams = {}) =>
    api.get<ReportData[R]>(`/reports/${name}`, params),
  /** Export CSV calculé par le serveur avec les mêmes filtres que l'écran. */
  exportCsv: (name: ReportName, params: ReportParams = {}) =>
    api.blob(`/reports/${name}/export`, { ...params, format: "csv" }),
};

/** Déclenche le téléchargement d'un `Blob` dans le navigateur. */
export function saveBlob(blob: Blob, filename: string) {
  // jsdom (tests) n'implémente pas createObjectURL : on n'échoue pas pour autant.
  if (typeof URL.createObjectURL !== "function") return;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
