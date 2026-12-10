import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { NotificationBell } from "@/components/NotificationBell";
import { Toaster } from "@/components/Toast";
import { DashboardPage } from "@/pages/DashboardPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { server } from "@/test/server";

import { ReportsPage } from "./ReportsPage";
import { privilegesOf } from "@/test/privileges";

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [
    { id: 1, uuid: "s-1", name: "PDV 1" },
    { id: 2, uuid: "s-2", name: "PDV 2" },
  ],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: {},
};

/** Affiche l'URL courante : permet de vérifier la navigation depuis une tuile ou une notification. */
function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname + loc.search}</div>;
}

function renderAt(path: string, el: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="*" element={el} />
        </Routes>
        <Where />
        <Toaster />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const DASHBOARD = {
  date: "2026-12-08",
  sales: { count: 3, total: 42000, margin: 9000 },
  cash: { openSessions: 1, registerCash: 15000, coffreCash: 250000 },
  alerts: { lowStock: 2, unreadNotifications: 4 },
};

const SALES = {
  count: 3,
  total: 42000,
  byStore: [{ storeId: 1, storeName: "PDV 1", count: 3, total: 42000 }],
  bySeller: [{ sellerId: 7, sellerName: "vendeur1", count: 3, total: 42000 }],
  byProduct: [{ productId: 9, productName: "Riz 1 kg", quantity: 12.5, total: 42000 }],
};

function notif(over: Record<string, unknown> = {}) {
  return {
    id: 5,
    uuid: "n5",
    type: "LOW_STOCK",
    title: "Stock bas : Riz 1 kg",
    message: "3 restants (seuil 5)",
    entityType: "Product",
    entityId: 9,
    isRead: false,
    createdAt: "2026-12-08T08:00:00Z",
    readAt: null,
    ...over,
  };
}

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("DashboardPage — indicateurs du jour (§5.2)", () => {
  it("affiche les indicateurs du serveur et mène au détail des alertes", async () => {
    let askedDate: string | null = null;
    server.use(
      http.get("*/api/v1/reports/dashboard", ({ request }) => {
        askedDate = new URL(request.url).searchParams.get("date");
        return HttpResponse.json(DASHBOARD);
      }),
    );
    renderAt("/", <DashboardPage />);

    const lowStock = await screen.findByRole("link", { name: /Alertes stock bas/ });
    expect(lowStock).toHaveTextContent("2");
    expect(screen.getByRole("link", { name: /Total ventes/ })).toHaveTextContent("42 000");
    expect(screen.getByRole("link", { name: /Marge/ })).toHaveTextContent("9 000");
    expect(screen.getByRole("link", { name: /Notifications non lues/ })).toHaveTextContent("4");
    expect(askedDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);

    await userEvent.click(lowStock);
    expect(screen.getByTestId("where")).toHaveTextContent("/stock?low=1");
  });

  it("n'interroge pas le rapport pour un rôle sans droit (RG-X6) : accueil + notifications", async () => {
    useSession
      .getState()
      .setContext({ ...OWNER, roles: ["SELLER"], privileges: privilegesOf("SELLER") });
    // Aucun handler /reports/dashboard : un appel ferait échouer le test (onUnhandledRequest).
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({ unread: 1, results: [notif()] }),
      ),
    );
    renderAt("/", <DashboardPage />);
    expect(
      await screen.findByRole("link", { name: /Notifications non lues\s*1/ }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Alertes stock bas/)).not.toBeInTheDocument();
  });
});

describe("ReportsPage — rapports & export CSV (§13.11)", () => {
  it("affiche le rapport des ventes, transmet les filtres et exporte avec les mêmes filtres", async () => {
    const seen: Record<string, string>[] = [];
    let exported: Record<string, string> | undefined;
    server.use(
      http.get("*/api/v1/products", () =>
        HttpResponse.json({ count: 0, next: null, previous: null, results: [] }),
      ),
      http.get("*/api/v1/reports/sales", ({ request }) => {
        seen.push(Object.fromEntries(new URL(request.url).searchParams));
        return HttpResponse.json(SALES);
      }),
      http.get("*/api/v1/reports/sales/export", ({ request }) => {
        exported = Object.fromEntries(new URL(request.url).searchParams);
        return new HttpResponse("productId,productName,quantity,total\n9,Riz 1 kg,12.5,42000\n", {
          headers: { "Content-Type": "text/csv" },
        });
      }),
    );
    renderAt("/reports", <ReportsPage />);

    expect(await screen.findByText("vendeur1")).toBeInTheDocument();
    expect(screen.getByText("Riz 1 kg")).toBeInTheDocument();
    expect(screen.getByText("12,5")).toBeInTheDocument();

    const filters = screen.getByLabelText("Filtres");
    await userEvent.type(within(filters).getByLabelText("Du"), "2026-12-01");
    await userEvent.selectOptions(within(filters).getByLabelText("Point de vente"), "2");
    await screen.findByText("vendeur1");
    expect(seen.at(-1)).toEqual({ from: "2026-12-01", storeId: "2" });

    await userEvent.click(screen.getByRole("button", { name: "Exporter en CSV" }));
    expect(await screen.findByText("Export CSV téléchargé.")).toBeInTheDocument();
    expect(exported).toEqual({ from: "2026-12-01", storeId: "2", format: "csv" });
  });

  it("change de rapport par onglet (URL) et n'envoie que les filtres qu'il accepte", async () => {
    let marginParams: Record<string, string> | undefined;
    server.use(
      http.get("*/api/v1/products", () =>
        HttpResponse.json({ count: 0, next: null, previous: null, results: [] }),
      ),
      http.get("*/api/v1/reports/sales", () => HttpResponse.json(SALES)),
      http.get("*/api/v1/reports/expenses", () =>
        HttpResponse.json({
          total: 12000,
          byCategory: [
            { categoryId: 1, name: "Loyer", total: 12000, monthlyBudget: 10000, overBudget: true },
          ],
        }),
      ),
      http.get("*/api/v1/reports/margin", ({ request }) => {
        marginParams = Object.fromEntries(new URL(request.url).searchParams);
        return HttpResponse.json({
          totalRevenue: 4000,
          totalCost: 2800,
          totalMargin: 1200,
          byProduct: [
            { productId: 9, productName: "Riz 1 kg", revenue: 4000, cost: 2800, margin: 1200 },
          ],
        });
      }),
    );
    renderAt("/reports?r=expenses", <ReportsPage />);

    expect(await screen.findByText("budget dépassé")).toBeInTheDocument();
    await userEvent.type(
      within(screen.getByLabelText("Filtres")).getByLabelText("Au"),
      "2026-12-31",
    );

    await userEvent.click(screen.getByRole("tab", { name: "Marge" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/reports?r=margin");
    expect(await screen.findByText("Coût des ventes")).toBeInTheDocument();
    // Le filtre « Au » est commun aux deux rapports ; le rapport Marge n'a pas de « Produit ».
    expect(marginParams).toEqual({ to: "2026-12-31" });
    expect(within(screen.getByLabelText("Filtres")).queryByLabelText("Produit")).toBeNull();
  });
});

describe("Notifications — cloche et centre (§13.11)", () => {
  it("la cloche affiche le nombre de non lues", async () => {
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({ unread: 3, results: [notif()] }),
      ),
    );
    renderAt("/", <NotificationBell />);
    expect(
      await screen.findByRole("link", { name: "Notifications (3 non lues)" }),
    ).toBeInTheDocument();
  });

  it("marque une notification lue, puis tout lu", async () => {
    let unread = [notif(), notif({ id: 6, uuid: "n6", type: "CASH_DIFFERENCE", title: "Écart" })];
    const readIds: string[] = [];
    let readAll = false;
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({ unread: unread.length, results: unread }),
      ),
      http.post("*/api/v1/notifications/:id/read", ({ params }) => {
        readIds.push(String(params.id));
        unread = unread.filter((n) => String(n.id) !== params.id);
        return HttpResponse.json(notif({ id: Number(params.id), isRead: true }));
      }),
      http.post("*/api/v1/notifications/read-all", () => {
        readAll = true;
        const count = unread.length;
        unread = [];
        return HttpResponse.json({ markedRead: count });
      }),
    );
    renderAt("/notifications", <NotificationsPage />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Marquer « Stock bas : Riz 1 kg » comme lue" }),
    );
    expect(await screen.findByRole("button", { name: "Non lues (1)" })).toBeInTheDocument();
    expect(readIds).toEqual(["5"]);
    expect(screen.queryByText("Stock bas : Riz 1 kg")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Tout marquer comme lu" }));
    expect(await screen.findByText("Aucune notification non lue.")).toBeInTheDocument();
    expect(readAll).toBe(true);
    expect(screen.getByRole("button", { name: "Tout marquer comme lu" })).toBeDisabled();
  });

  it("« Ouvrir » marque lue et mène à l'écran concerné (dépense à valider)", async () => {
    let read = false;
    server.use(
      http.get("*/api/v1/notifications", () =>
        HttpResponse.json({
          unread: 1,
          results: [notif({ id: 8, type: "EXPENSE_PENDING", title: "Dépense à valider" })],
        }),
      ),
      http.post("*/api/v1/notifications/8/read", () => {
        read = true;
        return HttpResponse.json(notif({ id: 8, isRead: true }));
      }),
    );
    renderAt("/notifications", <NotificationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Ouvrir" }));
    expect(screen.getByTestId("where")).toHaveTextContent("/expenses?status=PENDING");
    await expect.poll(() => read).toBe(true);
  });
});
