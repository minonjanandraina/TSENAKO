// Libellés des statuts de documents (vente, achat, retour, inventaire, réappro…).
const LABELS: Record<string, string> = {
  init: "Initiée",
  paid: "Payée",
  booked: "Livrée",
  cancelled: "Annulée",
  DRAFT: "Brouillon",
  ORDERED: "Commandé",
  PURCHASED: "Acheté",
  LABELED: "Étiqueté",
  DELIVERED: "Livré",
  RECEIVED: "Réceptionné",
  CANCELLED: "Annulé",
  VALIDATED: "Validé",
  REQUESTED: "Demandé",
  APPROVED: "Approuvé",
  REJECTED: "Rejeté",
  FULFILLED: "Satisfait",
  OPEN: "Ouverte",
  CLOSED: "Clôturée",
  PENDING: "À valider",
  PREPARATION: "En préparation",
  SENT: "Envoyé",
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={`badge badge-${status.toLowerCase()}`}>{LABELS[status] ?? status}</span>;
}
