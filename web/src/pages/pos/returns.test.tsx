import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import { ReceivablesPage } from "./ReceivablesPage";
import { SaleReturnsPage } from "./SaleReturnsPage";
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

function page<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

const PRODUCTS = page([
  { id: 1, uuid: "p1", name: "Riz", code: "R1", unit: "KG", barcode: null, photo: null, minStock: null, productType: 1, company: 1, insertDate: "2026-01-01" },
]);

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("SaleReturnsPage — créer un avoir (§13.6, RG-V9)", () => {
  it("crée un retour CREDIT_NOTE sur une vente livrée, lignes ≤ returnableQuantity", async () => {
    let created: { lines: { saleLineId: number; quantity: number }[]; refundMode: string } | undefined;
    const bookedSale = {
      id: 5, uuid: "sa5", store: 1, customer: 2, saleDate: "2026-11-20", totalAmount: 9000,
      reference: "V-000005", status: "booked", type: "retail", paymentType: "CREDIT",
      paidAmount: 0, discountAmount: 0, note: null,
      lines: [{ id: 50, uuid: "sl50", product: 1, quantity: 3, unitPrice: 3000, lineAmount: 9000, discountAmount: 0, unitCost: 2000, returnableQuantity: 3 }],
    };
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/sales", () => HttpResponse.json(page([bookedSale]))),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/sale-returns", () => HttpResponse.json(page([]))),
      http.post("*/api/v1/sale-returns", async ({ request }) => {
        created = (await request.json()) as typeof created;
        return HttpResponse.json({ id: 9, uuid: "sr9", status: "DRAFT", refundMode: created!.refundMode, lines: [] }, { status: 201 });
      }),
    );

    renderPage(<SaleReturnsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Nouveau retour" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Vente livrée/), "5");
    await userEvent.type(within(dialog).getByLabelText(/Quantité à retourner/), "2");
    await userEvent.type(within(dialog).getByLabelText(/Motif/), "Produit abîmé");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Mode de remboursement/), "CREDIT_NOTE");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le retour" }));

    expect(await screen.findByText("Retour créé (brouillon).")).toBeInTheDocument();
    expect(created?.lines).toEqual([{ saleLineId: 50, quantity: 2 }]);
    expect(created?.refundMode).toBe("CREDIT_NOTE");
  });

  it("valide un retour en brouillon", async () => {
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/sale-returns", () =>
        HttpResponse.json(page([{ id: 9, uuid: "sr9", sale: 5, storage: 1, reference: null, status: "DRAFT", returnDate: "2026-11-26", reason: "x", totalAmount: 6000, refundMode: "CASH", cashSession: null, lines: [{ id: 1, uuid: "l", saleLine: 50, product: 1, quantity: 2, unitPrice: 3000, lineAmount: 6000 }] }])),
      ),
      http.post("*/api/v1/sale-returns/9/validate", () =>
        HttpResponse.json({ id: 9, status: "VALIDATED" }),
      ),
    );

    renderPage(<SaleReturnsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Valider" }));
    expect(await screen.findByText("Retour validé.")).toBeInTheDocument();
  });
});

describe("ReceivablesPage — encours & remboursement (RG-V10)", () => {
  it("affiche l'encours et encaisse un remboursement de crédit", async () => {
    let repaid: { customerId: number; amount: number; sessionId: number } | undefined;
    server.use(
      http.get("*/api/v1/reports/receivables", () =>
        HttpResponse.json({
          total: 12000,
          aging: { d0_30: 12000, d31_60: 0, d61_90: 0, d90_plus: 0 },
          customers: [{ customerId: 2, name: "Rakoto", outstanding: 12000 }],
        }),
      ),
      http.get("*/api/v1/cash-sessions", () =>
        HttpResponse.json(page([{ id: 7, uuid: "se7", cashRegister: 1, coffre: 1, openedAt: "x", initialFloat: 0, closedAt: null, countedAmount: null, theoreticalAmount: null, difference: null, status: "OPEN" }])),
      ),
      http.post("*/api/v1/credit-repayments", async ({ request }) => {
        repaid = (await request.json()) as typeof repaid;
        return HttpResponse.json({ id: 1 }, { status: 201 });
      }),
    );

    renderPage(<ReceivablesPage />);
    expect(await screen.findByText("Rakoto")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Encaisser un remboursement" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Montant reçu/), "5000");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Session de caisse/), "7");
    await userEvent.click(within(dialog).getByRole("button", { name: "Encaisser" }));

    expect(await screen.findByText("Remboursement encaissé.")).toBeInTheDocument();
    expect(repaid).toEqual({ customerId: 2, amount: 5000, sessionId: 7, mode: undefined });
  });
});
