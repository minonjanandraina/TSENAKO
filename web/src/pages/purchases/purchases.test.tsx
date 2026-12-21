import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import { NewPurchasePage } from "./NewPurchasePage";
import { PurchaseDetailPage } from "./PurchaseDetailPage";
import { PurchasesPage } from "./PurchasesPage";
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

function renderPage(el: React.ReactElement, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        {el}
        <Toaster />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function page<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

const SUPPLIERS = page([{ id: 2, uuid: "su2", name: "Grossiste A", phone: null, address: null, isActive: true, company: 1 }]);
const STORAGES = page([{ id: 1, uuid: "st1", name: "Dépôt central", code: "D1", address: "x", level: 1, parent: null, company: 1, insertDate: null }]);
const PRODUCTS = page([
  { id: 1, uuid: "p1", name: "Ciment", code: "C1", unit: "PIECE", barcode: null, photo: null, minStock: null, productType: 1, company: 1, insertDate: "2026-01-01" },
  { id: 2, uuid: "p2", name: "Fer", code: "F1", unit: "PIECE", barcode: null, photo: null, minStock: null, productType: 1, company: 1, insertDate: "2026-01-01" },
]);
/** Paramétrage prix : Ciment a un prix d'achat de référence (fractionnaire), Fer n'en a pas. */
const PRICES = page([
  { id: 1, uuid: "pp1", product: 1, initPrice: 10000 / 12, retailSalesAmount: 1200, retailPriceMax: 1500, wholesalePrice: null, dateValidFrom: "2026-01-01", dateValidTo: null, isActive: true, insertDate: "2026-01-01" },
]);

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

/** Rend les écrans Achats avec leurs vraies routes (liste → saisie → détail). */
function renderPurchases(path: string) {
  return renderPage(
    <Routes>
      <Route path="/purchases" element={<PurchasesPage />} />
      <Route path="/purchases/new" element={<NewPurchasePage />} />
      <Route path="/purchases/:id" element={<PurchaseDetailPage />} />
    </Routes>,
    path,
  );
}

const DELIVERED = {
  id: 11, uuid: "pu11", supplier: 2, storage: 1, reference: "A-000011", status: "DELIVERED",
  orderDate: "2026-11-20", deliveredDate: "2026-11-25", receivedDate: null, totalAmount: 7000, note: null,
  lines: [{ id: 110, uuid: "pl110", product: 1, quantityOrdered: 10, quantityReceived: null, unitPrice: 700, lineAmount: 7000 }],
};

describe("Achats — cycle (§13.8)", () => {
  it("saisit un achat depuis le catalogue (prix pré-rempli : référence produit, sinon CMUP) puis ouvre le détail", async () => {
    let body: { supplierId: number; storageId: number; lines: unknown[] } | undefined;
    const draft = { ...DELIVERED, id: 10, reference: null, status: "DRAFT", orderDate: null, deliveredDate: null };
    server.use(
      http.get("*/api/v1/purchases", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/suppliers", () => HttpResponse.json(SUPPLIERS)),
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/product-parameters", () => HttpResponse.json(PRICES)),
      http.get("*/api/v1/stocks", () =>
        HttpResponse.json({ results: [
          { storageId: 1, productId: 1, quantity: 5, avgCost: 650.4 },
          { storageId: 1, productId: 2, quantity: 3, avgCost: 2499.5 },
        ] }),
      ),
      http.post("*/api/v1/purchases", async ({ request }) => {
        body = (await request.json()) as typeof body;
        return HttpResponse.json(draft, { status: 201 });
      }),
      http.get("*/api/v1/purchases/10", () => HttpResponse.json(draft)),
    );

    renderPurchases("/purchases");
    await userEvent.click(await screen.findByRole("button", { name: "Nouvel achat" }));
    await userEvent.selectOptions(await screen.findByLabelText(/Fournisseur/), "2");
    await userEvent.selectOptions(screen.getByLabelText(/Dépôt destinataire/), "1");
    const tile = await screen.findByRole("button", { name: /Ciment.*stock : 5/ });
    await userEvent.click(tile);
    // Prix d'achat de référence du paramétrage produit (10 000 Ar / 12), pas le CMUP du dépôt.
    expect(screen.getByLabelText("Prix unitaire — Ciment")).toHaveValue("833,33");
    expect(screen.getByText(/· prix d'achat de référence/)).toBeInTheDocument();
    // Fer n'a pas de prix de référence : repli sur le CMUP du dépôt.
    await userEvent.click(screen.getByRole("button", { name: /Fer.*stock : 3/ }));
    expect(screen.getByLabelText("Prix unitaire — Fer")).toHaveValue("2499,5");
    await userEvent.click(tile); // second clic : +1
    const price = screen.getByLabelText("Prix unitaire — Ciment");
    await userEvent.clear(price);
    await userEvent.type(price, "812,5"); // saisie décimale à la main
    await userEvent.click(screen.getByRole("button", { name: "Créer l'achat" }));

    expect(await screen.findByText("Achat créé (brouillon).")).toBeInTheDocument();
    expect(body).toEqual({
      supplierId: 2,
      storageId: 1,
      lines: [
        { productId: 1, quantityOrdered: 2, unitPrice: 812.5 },
        { productId: 2, quantityOrdered: 1, unitPrice: 2499.5 },
      ],
    });
    expect(await screen.findByRole("heading", { name: /Achat brouillon #10/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Passer à « Commandé »" })).toBeInTheDocument();
  });

  it("réceptionne un achat livré depuis son détail (quantités saisies dans le tableau)", async () => {
    let received: { receivedQuantities: Record<string, number> } | undefined;
    server.use(
      http.get("*/api/v1/purchases", () => HttpResponse.json(page([DELIVERED]))),
      http.get("*/api/v1/purchases/11", () => HttpResponse.json(DELIVERED)),
      http.get("*/api/v1/suppliers", () => HttpResponse.json(SUPPLIERS)),
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.post("*/api/v1/purchases/11/receive", async ({ request }) => {
        received = (await request.json()) as typeof received;
        return HttpResponse.json({ ...DELIVERED, status: "RECEIVED" });
      }),
    );

    renderPurchases("/purchases");
    await userEvent.click(await screen.findByRole("button", { name: "À réceptionner (1)" }));
    await userEvent.click(await screen.findByText("A-000011"));
    await userEvent.click(await screen.findByRole("button", { name: "Réceptionner" }));
    const qty = screen.getByLabelText("Reçu — Ciment");
    expect(qty).toHaveValue("10"); // défaut = quantité commandée (RG-A4)
    await userEvent.clear(qty);
    await userEvent.type(qty, "9");
    await userEvent.click(screen.getByRole("button", { name: "Confirmer la réception" }));

    expect(await screen.findByText(/Réception enregistrée/)).toBeInTheDocument();
    expect(received?.receivedQuantities).toEqual({ "110": 9 });
  });
});
