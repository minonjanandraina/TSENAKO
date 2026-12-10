// Notifications (§13.11) : générées par le serveur (stock bas, écart de caisse, échéance de prêt,
// dépense à valider, demande de réappro). Le web les liste et les marque lues ; rien d'autre.
import { api } from "./api";

export type NotificationType =
  | "LOW_STOCK"
  | "LOAN_DUE"
  | "LOAN_LATE"
  | "CASH_DIFFERENCE"
  | "EXPENSE_PENDING"
  | "REPLENISHMENT_REQUEST"
  | "TRANSFER_SENT";

export interface Notification {
  id: number;
  uuid: string;
  type: NotificationType | string;
  title: string | null;
  message: string | null;
  entityType: string | null;
  entityId: number | null;
  isRead: boolean;
  createdAt: string;
  readAt: string | null;
}

export interface NotificationList {
  unread: number;
  results: Notification[];
}

export const NOTIFICATION_LABEL: Record<NotificationType, string> = {
  LOW_STOCK: "Stock bas",
  LOAN_DUE: "Échéance de prêt proche",
  LOAN_LATE: "Échéance de prêt en retard",
  CASH_DIFFERENCE: "Écart de caisse",
  EXPENSE_PENDING: "Dépense à valider",
  REPLENISHMENT_REQUEST: "Demande de réappro",
  TRANSFER_SENT: "Transfert à réceptionner",
};

/** Écran cible d'une notification (l'objet concerné, ou la liste filtrée qui le contient). */
export function notificationTarget(
  n: Pick<Notification, "type"> & Partial<Pick<Notification, "entityId">>,
): string | null {
  switch (n.type) {
    case "LOW_STOCK":
      return "/stock?low=1";
    case "CASH_DIFFERENCE":
    case "LOAN_DUE":
    case "LOAN_LATE":
      return "/treasury";
    case "EXPENSE_PENDING":
      return "/expenses?status=PENDING";
    case "REPLENISHMENT_REQUEST":
      return "/replenishments";
    case "TRANSFER_SENT":
      return n.entityId ? `/transfers/${n.entityId}` : "/transfers";
    default:
      return null;
  }
}

export const notifications = {
  list: (params?: { isRead?: "0" | "1"; type?: string }) =>
    api.get<NotificationList>("/notifications", params),
  read: (id: number) => api.post<Notification>(`/notifications/${id}/read`, {}),
  readAll: () => api.post<{ markedRead: number }>("/notifications/read-all", {}),
};

/** Clé de cache partagée par la cloche, la page et le tableau de bord. */
export const NOTIFICATIONS_KEY = ["notifications"] as const;
