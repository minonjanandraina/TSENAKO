// Domaine Achats (§13.8). Document à statut : cycle par **actions** (advance / receive / pay /
// cancel), jamais de PATCH. Montants de ligne RG-M7 : on saisit le prix unitaire (double), le
// serveur calcule le montant. La dette fournisseur réelle est calculée par le serveur.
import { api } from "./api";
import { type Paginated, refKey } from "./crud";

export type PurchaseStatus =
  | "DRAFT"
  | "ORDERED"
  | "PURCHASED"
  | "LABELED"
  | "DELIVERED"
  | "RECEIVED"
  | "CANCELLED";

export type PaymentMode = "CASH" | "MOBILE_MONEY" | "BANK";

export interface PurchaseLine {
  id: number;
  uuid: string;
  product: number;
  quantityOrdered: number;
  quantityReceived: number | null;
  unitPrice: number;
  lineAmount: number;
}

export interface Purchase {
  id: number;
  uuid: string;
  supplier: number;
  storage: number;
  reference: string | null;
  status: PurchaseStatus;
  orderDate: string | null;
  deliveredDate: string | null;
  receivedDate: string | null;
  totalAmount: number;
  note: string | null;
  lines: PurchaseLine[];
  updatedAt?: string;
}

export interface CreatePurchaseInput {
  supplierId: number;
  storageId: number;
  lines: { productId: number; quantityOrdered: number; unitPrice: number }[];
  note?: string;
}

export interface Payables {
  total: number;
  suppliers: { supplierId: number; name: string; debt: number }[];
}

/** Étapes où « Avancer » s'applique ; au-delà (`DELIVERED`) on réceptionne. */
export const ADVANCEABLE: PurchaseStatus[] = ["DRAFT", "ORDERED", "PURCHASED", "LABELED"];

export const PURCHASE_STATUS_LABEL: Record<PurchaseStatus, string> = {
  DRAFT: "Brouillon",
  ORDERED: "Commandé",
  PURCHASED: "Acheté",
  LABELED: "Étiqueté",
  DELIVERED: "Livré",
  RECEIVED: "Réceptionné",
  CANCELLED: "Annulé",
};

export const purchases = {
  list: (params?: Record<string, string | number>) =>
    api.get<Paginated<Purchase>>("/purchases", params),
  get: (ref: number | string) => api.get<Purchase>(`/purchases/${refKey(ref)}`),
  create: (body: CreatePurchaseInput) => api.post<Purchase>("/purchases", body),
  advance: (id: number) => api.post<Purchase>(`/purchases/${id}/advance`, {}),
  receive: (id: number, body: { receivedQuantities?: Record<number, number> }) =>
    api.post<Purchase>(`/purchases/${id}/receive`, body),
  pay: (id: number, body: { amount: number; coffreId: number; mode?: PaymentMode }) =>
    api.post<Purchase>(`/purchases/${id}/pay`, body),
  cancel: (id: number, body: { reason: string }) =>
    api.post<Purchase>(`/purchases/${id}/cancel`, body),
};

export const payablesReport = () => api.get<Payables>("/reports/payables");
