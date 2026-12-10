// Rôles de départ du serveur (server/accounts/privileges.py, DEFAULT_ROLES), pour les tests.
import { ALL_PRIVILEGES, type Privilege } from "@/auth/privileges";

const MANAGER_EXCLUDED: Privilege[] = [
  "expense_category.manage",
  "capital.manage",
  "accounting.close",
  "company.manage",
  "user.manage",
  "device.manage",
];

export const DEFAULT_ROLE_PRIVILEGES: Record<string, Privilege[]> = {
  OWNER: [...ALL_PRIVILEGES],
  MANAGER: ALL_PRIVILEGES.filter((p) => !MANAGER_EXCLUDED.includes(p)),
  CASHIER: [
    "sale.create",
    "sale.pay",
    "sale_return.create",
    "cash_session.manage",
    "credit.repay",
    "customer.manage",
    "expense.create",
  ],
  SELLER: ["sale.create", "customer.manage"],
  STORAGE_AGENT: [
    "sale.deliver",
    "stock.view",
    "stock.adjust",
    "stock_count.manage",
    "replenishment.request",
    "purchase.receive",
    "transfer.send",
    "transfer.receive",
  ],
  PURCHASING_AGENT: ["purchase.manage", "supplier.manage"],
};

/** Union des privilèges des rôles de départ donnés. */
export function privilegesOf(...roles: string[]): string[] {
  return [...new Set(roles.flatMap((r) => DEFAULT_ROLE_PRIVILEGES[r] ?? []))];
}
