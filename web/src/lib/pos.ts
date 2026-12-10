// Domaine POS (ventes & caisse) — documents métier (§13.6/13.7). Contrairement aux référentiels,
// l'écriture passe par des **actions** (`/{id}/pay`, `/deliver`, `/cancel`, `/close`), jamais par
// PATCH de statut. Les montants de référence (total, écart) viennent du serveur ; le web n'estime
// que pour l'affichage (§4).
import { api } from "./api";
import { type Paginated, refKey } from "./crud";

export type SaleStatus = "init" | "paid" | "booked" | "cancelled";
export type SaleType = "retail" | "wholesale";
export type PaymentType = "CASH" | "CREDIT" | "MIXED";

export interface SaleLine {
  id: number;
  uuid: string;
  product: number;
  quantity: number;
  unitPrice: number;
  lineAmount: number;
  discountAmount: number;
  unitCost: number | null;
  returnableQuantity?: number;
}

export interface Sale {
  id: number;
  uuid: string;
  store: number;
  customer: number | null;
  saleDate: string;
  totalAmount: number;
  reference: string | null;
  status: SaleStatus;
  type: SaleType;
  paymentType: PaymentType | null;
  paidAmount: number;
  discountAmount: number;
  note: string | null;
  lines: SaleLine[];
  updatedAt?: string;
}

export interface CashRegister {
  id: number;
  uuid: string;
  name: string;
  store: number;
  isActive: boolean;
}

export interface Coffre {
  id: number;
  uuid: string;
  name: string;
  company: number;
  isActive: boolean;
}

export type SessionStatus = "OPEN" | "CLOSED";

export interface CashSession {
  id: number;
  uuid: string;
  cashRegister: number;
  coffre: number;
  openedAt: string;
  initialFloat: number;
  closedAt: string | null;
  countedAmount: number | null;
  theoreticalAmount: number | null;
  difference: number | null;
  status: SessionStatus;
}

export interface SaleLineInput {
  productId: number;
  quantity: number;
  discountAmount?: number;
}

export interface CreateSaleInput {
  storeId: number;
  saleType?: SaleType;
  customerId?: number;
  discountAmount?: number;
  lines: SaleLineInput[];
  discountOverride?: boolean;
  note?: string;
}

/** Modification d'une vente `init` (`PUT /sales/{id}`, §13.6) : mêmes champs que la création, sans PDV. */
export type UpdateSaleInput = Omit<CreateSaleInput, "storeId">;

export interface PayInput {
  paymentType: PaymentType;
  paidAmount?: number;
  cashSessionId?: number;
  paymentMode?: string;
}

// --- Retours client / avoirs (§13.6, RG-V9/M8) ------------------------------
export type RefundMode = "CASH" | "MOBILE_MONEY" | "CREDIT_NOTE";
export type ReturnStatus = "DRAFT" | "VALIDATED" | "CANCELLED";

export interface SaleReturnLine {
  id: number;
  uuid: string;
  saleLine: number;
  product: number;
  quantity: number;
  unitPrice: number;
  lineAmount: number;
}

export interface SaleReturn {
  id: number;
  uuid: string;
  sale: number;
  storage: number;
  reference: string | null;
  status: ReturnStatus;
  returnDate: string;
  reason: string | null;
  totalAmount: number;
  refundMode: RefundMode;
  cashSession: number | null;
  lines: SaleReturnLine[];
  updatedAt?: string;
}

export interface CreateReturnInput {
  saleId: number;
  lines: { saleLineId: number; quantity: number }[];
  reason: string;
  refundMode: RefundMode;
  cashSessionId?: number;
}

// --- Encours & remboursement crédit (§13.11/13.7, RG-V10) -------------------
export interface Receivables {
  total: number;
  aging: { d0_30: number; d31_60: number; d61_90: number; d90_plus: number };
  customers: { customerId: number; name: string; outstanding: number }[];
}

export interface RepayInput {
  customerId: number;
  amount: number;
  sessionId: number;
  saleId?: number;
  mode?: string;
}

export const pos = {
  registers: () => api.get<Paginated<CashRegister>>("/cash-registers"),
  coffres: () => api.get<Paginated<Coffre>>("/coffres"),
  sessions: {
    list: (params?: Record<string, string | number>) =>
      api.get<Paginated<CashSession>>("/cash-sessions", params),
    open: (body: { cashRegisterId: number; coffreId: number; initialFloat: number }) =>
      api.post<CashSession>("/cash-sessions", body),
    close: (id: number, body: { countedAmount: number }) =>
      api.post<CashSession>(`/cash-sessions/${id}/close`, body),
  },
  sales: {
    list: (params?: Record<string, string | number>) => api.get<Paginated<Sale>>("/sales", params),
    get: (ref: number | string) => api.get<Sale>(`/sales/${refKey(ref)}`),
    create: (body: CreateSaleInput) => api.post<Sale>("/sales", body),
    update: (id: number, body: UpdateSaleInput) => api.put<Sale>(`/sales/${id}`, body),
    pay: (id: number, body: PayInput) => api.post<Sale>(`/sales/${id}/pay`, body),
    deliver: (id: number) => api.post<Sale>(`/sales/${id}/deliver`, {}),
    cancel: (id: number, body: { reason: string; refundSessionId?: number }) =>
      api.post<Sale>(`/sales/${id}/cancel`, body),
  },
  returns: {
    list: (params?: Record<string, string | number>) =>
      api.get<Paginated<SaleReturn>>("/sale-returns", params),
    create: (body: CreateReturnInput) => api.post<SaleReturn>("/sale-returns", body),
    validate: (id: number) => api.post<SaleReturn>(`/sale-returns/${id}/validate`, {}),
  },
};

export const finance = {
  receivables: (date?: string) =>
    api.get<Receivables>("/reports/receivables", date ? { date } : undefined),
  repay: (body: RepayInput) => api.post<unknown>("/credit-repayments", body),
};
