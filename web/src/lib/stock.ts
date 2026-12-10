// Domaine Stock & inventaire (§13.3). Le stock n'est jamais écrit directement : il découle des
// mouvements (ledger). Ajustement / transfert / ouverture créent des mouvements ; inventaire et
// réappro sont des documents à statut pilotés par actions. Montants/coûts = serveur.
import { api } from "./api";
import { type Paginated, refKey } from "./crud";

export interface StockRow {
  storageId: number;
  storageName?: string;
  productId: number;
  productName?: string | null;
  quantity: number;
  avgCost: number;
  valuation?: number;
}

export interface StockReport {
  totalValuation: number;
  belowThreshold: { storageId: number; productId: number; quantity: number; minStock: number }[];
  results: StockRow[];
}

export type MovementType = "IN" | "OUT" | "TRANSFER" | "ADJUST_IN" | "ADJUST_OUT";

export const MOVEMENT_LABEL: Record<MovementType, string> = {
  IN: "Entrée",
  OUT: "Sortie",
  TRANSFER: "Transfert",
  ADJUST_IN: "Ajustement +",
  ADJUST_OUT: "Ajustement −",
};

export interface StockMovement {
  id: number;
  uuid: string;
  product: number;
  storage: number;
  type: MovementType;
  quantity: number;
  unitCost: number | null;
  sourceStorage: number | null;
  destinationStorage: number | null;
  sourceType: string | null;
  movementDate: string | null;
  reference: string | null;
  note: string | null;
}

export type CountStatus = "DRAFT" | "VALIDATED" | "CANCELLED";

export interface StockCountLine {
  id: number;
  uuid: string;
  product: number;
  theoreticalQty: number | null;
  countedQty: number;
  difference: number | null;
}

export interface StockCount {
  id: number;
  uuid: string;
  storage: number;
  reference: string | null;
  status: CountStatus;
  countDate: string;
  note: string | null;
  lines: StockCountLine[];
  updatedAt?: string;
}

export type ReplenishmentStatus =
  "DRAFT" | "REQUESTED" | "APPROVED" | "REJECTED" | "FULFILLED" | "CANCELLED";

export interface ReplenishmentLine {
  id: number;
  uuid: string;
  product: number;
  quantityRequested: number;
  quantityApproved: number | null;
}

export interface Replenishment {
  id: number;
  uuid: string;
  requesterStorage: number;
  supplierStorage: number;
  reference: string | null;
  status: ReplenishmentStatus;
  requestDate: string;
  note: string | null;
  lines: ReplenishmentLine[];
  updatedAt?: string;
}

export const stock = {
  current: (params?: Record<string, string | number>) =>
    api.get<{ results: StockRow[] }>("/stocks", params),
  report: (params?: Record<string, string | number>) =>
    api.get<StockReport>("/reports/stock", params),
  movements: (params?: Record<string, string | number>) =>
    api.get<{ results: StockMovement[] }>("/stock-movements", params),
  adjust: (body: {
    storageId: number;
    productId: number;
    direction: "IN" | "OUT";
    quantity: number;
    note: string;
  }) => api.post<StockMovement>("/stock-movements/adjustments", body),
  opening: (body: { storageId: number; productId: number; quantity: number; unitCost: number }) =>
    api.post<StockMovement>("/stock-movements/opening", body),
};

export const stockCounts = {
  list: (params?: Record<string, string | number>) =>
    api.get<Paginated<StockCount>>("/stock-counts", params),
  get: (ref: number | string) => api.get<StockCount>(`/stock-counts/${refKey(ref)}`),
  create: (body: {
    storageId: number;
    lines: { productId: number; countedQty: number }[];
    note?: string;
  }) => api.post<StockCount>("/stock-counts", body),
  validate: (id: number) => api.post<StockCount>(`/stock-counts/${id}/validate`, {}),
  cancel: (id: number) => api.post<StockCount>(`/stock-counts/${id}/cancel`, {}),
};

export const replenishments = {
  list: (params?: Record<string, string | number>) =>
    api.get<Paginated<Replenishment>>("/replenishments", params),
  get: (ref: number | string) => api.get<Replenishment>(`/replenishments/${refKey(ref)}`),
  create: (body: {
    requesterStorageId: number;
    supplierStorageId: number;
    lines: { productId: number; quantityRequested: number }[];
  }) => api.post<Replenishment>("/replenishments", body),
  submit: (id: number) => api.post<Replenishment>(`/replenishments/${id}/submit`, {}),
  approve: (id: number, approvedQuantities?: Record<number, number>) =>
    api.post<Replenishment>(`/replenishments/${id}/approve`, { approvedQuantities }),
  reject: (id: number, reason: string) =>
    api.post<Replenishment>(`/replenishments/${id}/reject`, { reason }),
  /** Satisfaire = créer le transfert en préparation (RG-S10) ; renvoie son id. */
  fulfill: (id: number) =>
    api.post<Replenishment & { transferId: number }>(`/replenishments/${id}/fulfill`, {}),
};

// --- Transferts entre dépôts (document, RG-S10) ------------------------------
export type TransferStatus = "PREPARATION" | "SENT" | "RECEIVED" | "CANCELLED";

export interface TransferLine {
  id: number;
  uuid: string;
  product: number;
  quantitySent: number;
  quantityReceived: number | null;
  unitCost: number | null; // CMUP source figé à l'envoi
}

export interface Transfer {
  id: number;
  uuid: string;
  sourceStorage: number;
  destinationStorage: number;
  replenishmentRequest: number | null;
  reference: string | null;
  status: TransferStatus;
  transferDate: string;
  note: string | null;
  sentAt: string | null;
  receivedAt: string | null;
  lines: TransferLine[];
  updatedAt?: string;
}

export interface TransferInput {
  sourceStorageId: number;
  destinationStorageId: number;
  lines: { productId: number; quantity: number }[];
  note?: string;
}

export const transfers = {
  list: (params?: Record<string, string | number>) =>
    api.get<Paginated<Transfer>>("/transfers", params),
  get: (ref: number | string) => api.get<Transfer>(`/transfers/${refKey(ref)}`),
  create: (body: TransferInput) => api.post<Transfer>("/transfers", body),
  /** Remplace les lignes (et la note) d'un transfert en préparation. */
  update: (id: number, body: Pick<TransferInput, "lines" | "note">) =>
    api.put<Transfer>(`/transfers/${id}`, body),
  send: (id: number) => api.post<Transfer>(`/transfers/${id}/send`, {}),
  receive: (
    id: number,
    body: { receivedQuantities?: Record<number, number>; lossReason?: string },
  ) => api.post<Transfer>(`/transfers/${id}/receive`, body),
  cancel: (id: number, reason: string) => api.post<Transfer>(`/transfers/${id}/cancel`, { reason }),
};
