// Menu latéral groupé par activité (de l'usage quotidien au paramétrage), filtré par privilège
// (RG-X6) : un lien absent plutôt qu'un écran en 403 ; un groupe sans lien visible disparaît.
import type { Privilege } from "@/auth/privileges";

import type { IconName } from "./Icon";

export interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  privileges?: Privilege[]; // l'un d'eux suffit ; absent = tout utilisateur connecté
}

export interface NavGroup {
  label: string;
  icon: IconName;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Accueil",
    icon: "home",
    items: [
      { to: "/", label: "Tableau de bord", icon: "dashboard" },
      { to: "/notifications", label: "Notifications", icon: "bell" },
    ],
  },
  {
    // Le comptoir : vendre, rembourser un retour, ouvrir / clôturer la session de caisse.
    label: "Caisse",
    icon: "store",
    items: [
      { to: "/sales", label: "Ventes", icon: "cart", privileges: ["sale.create"] },
      {
        to: "/sale-returns",
        label: "Retours",
        icon: "undo",
        privileges: ["sale_return.create", "sale_return.validate"],
      },
      {
        to: "/cash",
        label: "Sessions de caisse",
        icon: "banknote",
        privileges: ["cash_session.manage"],
      },
    ],
  },
  {
    // CRM léger : qui sont mes clients, qui me doit quoi.
    label: "Clients",
    icon: "users",
    items: [
      { to: "/customers", label: "Clients", icon: "contact" },
      { to: "/receivables", label: "Encours clients", icon: "clock", privileges: ["report.view"] },
    ],
  },
  {
    // L'argent côté gestion : dépenses, coffre, apports, budgets.
    label: "Trésorerie",
    icon: "bank",
    items: [
      {
        to: "/expenses",
        label: "Dépenses",
        icon: "receipt",
        privileges: ["expense.create", "expense.approve"],
      },
      {
        to: "/treasury",
        label: "Coffre & apports",
        icon: "safe",
        privileges: ["treasury.view", "capital.manage"],
      },
      {
        to: "/expense-categories",
        label: "Catégories de dépense",
        icon: "tag",
        privileges: ["treasury.view", "expense_category.manage"],
      },
    ],
  },
  {
    label: "Stock",
    icon: "warehouse",
    items: [
      { to: "/stock", label: "Stock", icon: "boxes", privileges: ["stock.view", "stock.adjust"] },
      {
        to: "/stock-counts",
        label: "Inventaires",
        icon: "clipboard",
        privileges: ["stock_count.manage", "stock_count.validate"],
      },
      {
        to: "/replenishments",
        label: "Réappro",
        icon: "refresh",
        privileges: ["replenishment.request", "replenishment.approve"],
      },
      {
        to: "/transfers",
        label: "Transferts",
        icon: "transfer",
        privileges: ["transfer.send", "transfer.receive"],
      },
    ],
  },
  {
    label: "Achats",
    icon: "truck",
    items: [
      {
        to: "/purchases",
        label: "Achats",
        icon: "bag",
        privileges: ["purchase.manage", "purchase.receive", "purchase.cancel"],
      },
      { to: "/suppliers", label: "Fournisseurs", icon: "factory" },
      {
        to: "/payables",
        label: "Dettes fournisseurs",
        icon: "wallet",
        privileges: ["report.view"],
      },
    ],
  },
  {
    label: "Catalogue",
    icon: "book",
    items: [
      { to: "/products", label: "Produits", icon: "package" },
      { to: "/categories", label: "Catégories", icon: "folder" },
    ],
  },
  {
    label: "Gestion",
    icon: "briefcase",
    items: [
      {
        to: "/accounting",
        label: "Comptabilité",
        icon: "ledger",
        privileges: ["accounting.view", "accounting.close"],
      },
      { to: "/reports", label: "Rapports", icon: "chart", privileges: ["report.view"] },
    ],
  },
  {
    label: "Paramétrage",
    icon: "sliders",
    items: [
      { to: "/places", label: "Lieux", icon: "pin" },
      // Chaque onglet a son privilège : on montre le lien dès qu'un onglet est accessible.
      {
        to: "/admin",
        label: "Administration",
        icon: "shield",
        privileges: ["company.manage", "user.manage", "device.view", "device.manage"],
      },
    ],
  },
];

/** Vrai si `pathname` relève de l'écran `to` (ses sous-pages comprises : /sales/12 → /sales). */
export function matches(pathname: string, to: string): boolean {
  if (to === "/") return pathname === "/";
  return pathname === to || pathname.startsWith(`${to}/`);
}

/** Libellé du groupe qui contient la page courante (ouvert d'office dans le menu). */
export function activeGroup(pathname: string, groups: NavGroup[]): string | undefined {
  return groups.find((g) => g.items.some((i) => matches(pathname, i.to)))?.label;
}

/** Groupes visibles pour ces privilèges, chacun réduit à ses liens autorisés. */
export function visibleNav(privileges: string[] | undefined): NavGroup[] {
  const allowed = (item: NavItem) =>
    !item.privileges || item.privileges.some((p) => privileges?.includes(p));
  return NAV_GROUPS.map((g) => ({ ...g, items: g.items.filter(allowed) })).filter(
    (g) => g.items.length > 0,
  );
}
