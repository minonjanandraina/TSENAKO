import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import { CashPage } from "./CashPage";
import { NewSalePage } from "./NewSalePage";
import { SaleDetailPage } from "./SaleDetailPage";
import { SalesPage } from "./SalesPage";
import { privilegesOf } from "@/test/privileges";

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [{ id: 1, uuid: "s-1", name: "PDV 1" }],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: {},
};

function renderPage(el: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        {el}
        <Toaster />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Rendu avec routes réelles (liste → détail → édition), à partir de `path`. */
function renderRoutes(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/sales" element={<SalesPage />} />
          <Route path="/sales/new" element={<NewSalePage />} />
          <Route path="/sales/:id" element={<SaleDetailPage />} />
          <Route path="/sales/:id/edit" element={<NewSalePage />} />
        </Routes>
        <Toaster />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function page<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

/** Magasin du PDV 1 (dépôt de vente 5) et son stock, lu par l'écran de saisie de vente. */
function storeStockHandlers(rows: { productId: number; quantity: number }[] = []) {
  return [
    http.get("*/api/v1/stores/1", () =>
      HttpResponse.json({
        id: 1,
        uuid: "s-1",
        name: "PDV 1",
        code: "P1",
        address: "",
        defaultStorage: 5,
        company: 1,
      }),
    ),
    http.get("*/api/v1/stocks", ({ request }) =>
      HttpResponse.json({
        results:
          new URL(request.url).searchParams.get("storageId") === "5"
            ? rows.map((r) => ({ storageId: 5, avgCost: 0, ...r }))
            : [],
      }),
    ),
  ];
}

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("CashPage — ouverture / clôture (§13.7)", () => {
  it("ouvre une session puis la clôture en affichant l'écart", async () => {
    let sessions: Record<string, unknown>[] = [];
    server.use(
      http.get("*/api/v1/cash-registers", () => HttpResponse.json(page([{ id: 1, uuid: "r1", name: "Caisse 1", store: 1, isActive: true }]))),
      http.get("*/api/v1/coffres", () => HttpResponse.json(page([{ id: 1, uuid: "co1", name: "Coffre principal", company: 1, isActive: true }]))),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page(sessions))),
      http.post("*/api/v1/cash-sessions", async ({ request }) => {
        const b = (await request.json()) as { initialFloat: number };
        const s = { id: 7, uuid: "se7", cashRegister: 1, coffre: 1, openedAt: "2026-11-26T08:00:00Z", initialFloat: b.initialFloat, closedAt: null, countedAmount: null, theoreticalAmount: null, difference: null, status: "OPEN" };
        sessions = [s];
        return HttpResponse.json(s, { status: 201 });
      }),
      http.post("*/api/v1/cash-sessions/7/close", async ({ request }) => {
        const b = (await request.json()) as { countedAmount: number };
        const s = { ...sessions[0], status: "CLOSED", countedAmount: b.countedAmount, theoreticalAmount: 50000, difference: b.countedAmount - 50000, closedAt: "2026-11-26T18:00:00Z" };
        sessions = [s];
        return HttpResponse.json(s);
      }),
    );

    renderPage(<CashPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Ouvrir une session" }));
    const openDialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(openDialog).getByLabelText(/Caisse/), "1");
    await userEvent.selectOptions(within(openDialog).getByLabelText(/Coffre/), "1");
    await userEvent.type(within(openDialog).getByLabelText(/Fond/), "50000");
    await userEvent.click(within(openDialog).getByRole("button", { name: "Ouvrir" }));

    expect(await screen.findByText("Session ouverte.")).toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: "Clôturer" }));
    const closeDialog = await screen.findByRole("dialog");
    await userEvent.type(within(closeDialog).getByLabelText(/comptées/i), "48000");
    await userEvent.click(within(closeDialog).getByRole("button", { name: "Clôturer" }));

    expect(await screen.findByText(/Écart : -2000 Ar/)).toBeInTheDocument();
  });
});

const RIZ = { id: 1, uuid: "p1", name: "Riz", code: "R1", unit: "KG", barcode: null, photo: null, minStock: null, productType: 1, company: 1, insertDate: "2026-01-01" };
const OPEN_SESSION = { id: 7, uuid: "se7", cashRegister: 1, coffre: 1, openedAt: "2026-11-26T08:00:00Z", initialFloat: 50000, closedAt: null, countedAmount: null, theoreticalAmount: null, difference: null, status: "OPEN" };

function initSale(): Record<string, unknown> {
  return {
    id: 3, uuid: "sa3", store: 1, customer: null, saleDate: "2026-11-26", totalAmount: 2000,
    reference: null, status: "init", type: "retail", paymentType: null, paidAmount: 0,
    discountAmount: 0, note: null,
    lines: [{ id: 30, uuid: "sl30", product: 1, quantity: 2, unitPrice: 1000, lineAmount: 2000, discountAmount: 0, unitCost: null, returnableQuantity: 0 }],
  };
}

describe("Parcours vente (§13.6) : liste → détail → encaisser → livrer → retours", () => {
  it("ouvre le détail au clic, encaisse, livre puis crée un retour", async () => {
    let sale = initSale();
    let createdReturn: { saleId: number; lines: unknown[] } | undefined;
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.get("*/api/v1/customers", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page([OPEN_SESSION]))),
      http.get("*/api/v1/sale-returns", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/sales", () => HttpResponse.json(page([sale]))),
      http.get("*/api/v1/sales/3", () => HttpResponse.json(sale)),
      http.post("*/api/v1/sales/3/pay", async ({ request }) => {
        const b = (await request.json()) as { paymentType: string };
        sale = { ...sale, status: "paid", paymentType: b.paymentType, paidAmount: 2000, reference: "V-000001" };
        return HttpResponse.json(sale);
      }),
      http.post("*/api/v1/sales/3/deliver", () => {
        const lines = (sale.lines as Record<string, unknown>[]).map((l) => ({ ...l, returnableQuantity: 2 }));
        sale = { ...sale, status: "booked", lines };
        return HttpResponse.json(sale);
      }),
      http.post("*/api/v1/sale-returns", async ({ request }) => {
        createdReturn = (await request.json()) as typeof createdReturn;
        return HttpResponse.json({ id: 9, uuid: "sr9", status: "DRAFT", lines: [] }, { status: 201 });
      }),
    );

    renderRoutes("/sales");
    // 1) clic sur la ligne → détail, avec le bouton Encaisser (vente init).
    await userEvent.click(await screen.findByText("— (brouillon #3)"));
    expect(await screen.findByRole("button", { name: "Modifier" })).toBeInTheDocument();
    expect(screen.queryByText(/Retours \/ avoirs/)).not.toBeInTheDocument();

    // 2) Encaisser depuis le détail.
    await userEvent.click(screen.getByRole("button", { name: "Encaisser" }));
    const payDialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(payDialog).getByLabelText(/Mode de règlement/), "CASH");
    await userEvent.click(within(payDialog).getByRole("button", { name: "Encaisser" }));
    expect(await screen.findByText("Vente encaissée.")).toBeInTheDocument();

    // 3) Après encaissement : section retours visible, plus de modification possible.
    expect(await screen.findByText(/Retours \/ avoirs/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Modifier" })).not.toBeInTheDocument();
    expect(screen.getByText(/possibles une fois la vente livrée/)).toBeInTheDocument();

    // Livrer → le retour devient possible.
    await userEvent.click(screen.getByRole("button", { name: "Livrer" }));
    expect(await screen.findByText("Vente livrée.")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Nouveau retour" }));
    const retDialog = await screen.findByRole("dialog");
    await userEvent.type(within(retDialog).getByLabelText(/Quantité à retourner/), "1");
    await userEvent.type(within(retDialog).getByLabelText(/Motif/), "Sac percé");
    await userEvent.selectOptions(within(retDialog).getByLabelText(/Session de caisse/), "7");
    await userEvent.click(within(retDialog).getByRole("button", { name: "Créer le retour" }));

    expect(await screen.findByText("Retour créé (brouillon).")).toBeInTheDocument();
    expect(createdReturn).toMatchObject({ saleId: 3, lines: [{ saleLineId: 30, quantity: 1 }] });
  });

  it("modifie une vente enregistrée (PUT) puis revient au détail", async () => {
    let sale = initSale();
    let putBody: { lines: { productId: number; quantity: number }[] } | undefined;
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.get("*/api/v1/product-parameters", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/customers", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/sale-returns", () => HttpResponse.json(page([]))),
      ...storeStockHandlers([{ productId: 1, quantity: 10 }]),
      http.get("*/api/v1/sales/3", () => HttpResponse.json(sale)),
      http.put("*/api/v1/sales/3", async ({ request }) => {
        putBody = (await request.json()) as typeof putBody;
        sale = { ...sale, totalAmount: 5000 };
        return HttpResponse.json(sale);
      }),
    );

    renderRoutes("/sales/3");
    await userEvent.click(await screen.findByRole("button", { name: "Modifier" }));
    const qty = await screen.findByLabelText("Qté");
    await userEvent.clear(qty);
    await userEvent.type(qty, "5");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText(/Vente enregistrée/)).toBeInTheDocument();
    expect(putBody?.lines).toEqual([{ productId: 1, quantity: 5 }]);
    expect(await screen.findByRole("button", { name: "Encaisser" })).toBeInTheDocument();
  });

  it("propose l'action Retour dans la liste uniquement pour une vente livrée", async () => {
    const booked = {
      ...initSale(), id: 4, uuid: "sa4", reference: "V-000004", status: "booked", paymentType: "CASH", paidAmount: 2000,
      lines: [{ id: 40, uuid: "sl40", product: 1, quantity: 2, unitPrice: 1000, lineAmount: 2000, discountAmount: 0, unitCost: 800, returnableQuantity: 2 }],
    };
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page([OPEN_SESSION]))),
      http.get("*/api/v1/sales", () => HttpResponse.json(page([initSale(), booked]))),
    );

    renderRoutes("/sales");
    // Une seule action Retour : celle de la vente livrée (pas sur le brouillon).
    const retour = await screen.findAllByRole("button", { name: "Retour" });
    expect(retour).toHaveLength(1);
    await userEvent.click(retour[0]);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Retour — V-000004/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Quantité à retourner/)).toBeInTheDocument();
  });
});

describe("Nouvelle vente — catalogue", () => {
  it("affiche les codes produit, filtre par catégorie (sous-catégories comprises) et montre le code dans le panier", async () => {
    const CIMENT = { ...RIZ, id: 2, uuid: "p2", name: "Ciment", code: "C9", productType: 3 };
    const HUILE = { ...RIZ, id: 4, uuid: "p4", name: "Huile", code: "H2", productType: 2 };
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ, CIMENT, HUILE]))),
      http.get("*/api/v1/product-types", () =>
        HttpResponse.json(
          page([
            { id: 1, name: "Alimentaire", code: "ALI", parent: null, insertDate: null },
            { id: 2, name: "Épicerie", code: "EPI", parent: 1, insertDate: null },
            { id: 3, name: "Bâtiment", code: "BAT", parent: null, insertDate: null },
          ]),
        ),
      ),
      http.get("*/api/v1/product-parameters", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/customers", () => HttpResponse.json(page([]))),
      // Stock du magasin : Riz 12, Huile 1, Ciment absent (0).
      ...storeStockHandlers([
        { productId: 1, quantity: 12 },
        { productId: 4, quantity: 1 },
      ]),
    );
    renderRoutes("/sales/new");

    // Stock disponible au magasin sur chaque tuile (dépôt par défaut du point de vente).
    expect(await screen.findByRole("button", { name: /Riz.*stock : 12/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Ciment.*stock : 0/ })).toBeInTheDocument();

    // Code produit sur chaque tuile.
    const riz = await screen.findByRole("button", { name: /R1.*Riz/ });
    expect(within(riz).getByText("R1")).toBeInTheDocument();

    // Catégories en boutons : « Alimentaire » → Riz (catégorie 1) et Huile (sous-catégorie 2),
    // pas Ciment ; la rangée des sous-catégories apparaît sous la catégorie choisie.
    const alim = await screen.findByRole("button", { name: "Alimentaire" });
    expect(screen.queryByRole("group", { name: "Sous-catégories" })).toBeNull();
    await userEvent.click(alim);
    expect(alim).toHaveAttribute("aria-pressed", "true");
    const subs = screen.getByRole("group", { name: "Sous-catégories" });
    expect(within(subs).getByRole("button", { name: "Épicerie" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Riz/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Huile/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ciment/ })).toBeNull();

    // Le produit choisi apparaît dans le panier avec son code.
    await userEvent.click(screen.getByRole("button", { name: /Huile/ }));
    const cartTitle = screen.getByRole("heading", { name: "Panier" });
    const cart = cartTitle.parentElement as HTMLElement;
    expect(within(cart).getByText("H2")).toBeInTheDocument();
    expect(within(cart).getByText("Huile")).toBeInTheDocument();
    expect(within(cart).getByText(/stock magasin : 1/)).toBeInTheDocument();
    // Quantité au-delà du stock : avertissement (le serveur tranche à la livraison).
    await userEvent.click(screen.getByRole("button", { name: /Huile/ }));
    expect(within(cart).getByText(/insuffisant pour livrer/)).toBeInTheDocument();

    // Sous-catégorie « Épicerie » : seulement Huile ; « Toutes » remet tout.
    await userEvent.click(within(subs).getByRole("button", { name: "Épicerie" }));
    expect(screen.queryByRole("button", { name: /R1.*Riz/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Toutes" }));
    expect(screen.getByRole("button", { name: /C9.*Ciment/ })).toBeInTheDocument();
  });
});
