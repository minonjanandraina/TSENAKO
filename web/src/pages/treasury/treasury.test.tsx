import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { AccountingPage } from "@/pages/accounting/AccountingPage";
import { server } from "@/test/server";

import { ExpensesPage } from "./ExpensesPage";
import { TreasuryPage } from "./TreasuryPage";
import { privilegesOf } from "@/test/privileges";

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [{ id: 1, uuid: "s-1", name: "PDV 1" }],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: { EXPENSE_PROOF_MIN_AMOUNT: "50000" },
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

const CATEGORY = {
  id: 1,
  uuid: "ec1",
  name: "Loyer",
  company: 1,
  glAccountCode: "613",
  monthlyBudget: null,
  approvalThreshold: 100000,
  isActive: true,
};
const COFFRE = { id: 1, uuid: "co1", name: "Coffre principal", company: 1, isActive: true };

function expense(over: Record<string, unknown> = {}) {
  return {
    id: 5,
    uuid: "ex5",
    category: 1,
    store: null,
    amount: 150000,
    mode: "CASH",
    source: "COFFRE",
    cashSession: null,
    expenseDate: "2026-12-07",
    justificationPhoto: "expense/ex5",
    description: "Loyer décembre",
    status: "PENDING",
    approvedAt: null,
    approvedBy: null,
    ...over,
  };
}

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("ExpensesPage — dépenses (§13.7, RG-D2/D3/D5)", () => {
  it("filtre « À valider » porté par l'URL (cible des notifications EXPENSE_PENDING)", async () => {
    const statuses: (string | null)[] = [];
    server.use(
      http.get("*/api/v1/expense-categories", () => HttpResponse.json(page([CATEGORY]))),
      http.get("*/api/v1/expenses", ({ request }) => {
        statuses.push(new URL(request.url).searchParams.get("status"));
        return HttpResponse.json({ results: [expense()] });
      }),
    );
    renderPage(<ExpensesPage />, "/expenses?status=PENDING");
    expect(await screen.findByText("Loyer décembre")).toBeInTheDocument();
    expect(statuses[0]).toBe("PENDING");
  });

  it("exige le justificatif au-delà du seuil, puis l'envoie après création (uuid client)", async () => {
    let created: Record<string, unknown> | undefined;
    let uploadedTo: string | undefined;
    server.use(
      http.get("*/api/v1/expense-categories", () => HttpResponse.json(page([CATEGORY]))),
      http.get("*/api/v1/expenses", () => HttpResponse.json({ results: [] })),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/coffres", () => HttpResponse.json(page([COFFRE]))),
      http.post("*/api/v1/expenses", async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          expense({ uuid: created.uuid, amount: 60000, status: "APPROVED" }),
          { status: 201 },
        );
      }),
      http.put("*/api/v1/media/expense/:uuid", ({ params }) => {
        uploadedTo = String(params.uuid);
        return HttpResponse.json({ path: `expense/${params.uuid}` }, { status: 201 });
      }),
    );

    renderPage(<ExpensesPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Nouvelle dépense" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Catégorie/), "1");
    await userEvent.type(within(dialog).getByLabelText(/Montant/), "60000");
    await userEvent.selectOptions(within(dialog).getByLabelText("Coffre"), "1");

    // Sans justificatif : refus côté client (anticipation RG-D5), aucun appel serveur.
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));
    expect(
      await screen.findByText(/Justificatif obligatoire à partir de 50000 Ar/),
    ).toBeInTheDocument();
    expect(created).toBeUndefined();

    const file = new File(["jpg"], "recu.jpg", { type: "image/jpeg" });
    await userEvent.upload(within(dialog).getByLabelText(/Justificatif/), file);
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Dépense enregistrée.")).toBeInTheDocument();
    expect(created).toMatchObject({
      categoryId: 1,
      amount: 60000,
      source: "COFFRE",
      coffreId: 1,
      mode: "CASH",
    });
    expect(created?.justificationPhoto).toBe(`expense/${String(created?.uuid)}`);
    expect(uploadedTo).toBe(created?.uuid);
  });

  it("valide une dépense à valider en choisissant le coffre", async () => {
    let approvedBody: Record<string, unknown> | undefined;
    let current = expense();
    server.use(
      http.get("*/api/v1/expense-categories", () => HttpResponse.json(page([CATEGORY]))),
      http.get("*/api/v1/expenses", () => HttpResponse.json({ results: [current] })),
      http.get("*/api/v1/cash-sessions", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/coffres", () => HttpResponse.json(page([COFFRE]))),
      http.post("*/api/v1/expenses/5/approve", async ({ request }) => {
        approvedBody = (await request.json()) as Record<string, unknown>;
        current = expense({ status: "APPROVED" });
        return HttpResponse.json(current);
      }),
    );

    renderPage(<ExpensesPage />);
    expect(await screen.findByText("Loyer décembre")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Valider" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Coffre/), "1");
    await userEvent.click(within(dialog).getByRole("button", { name: "Valider" }));

    expect(await screen.findByText("Dépense validée.")).toBeInTheDocument();
    expect(approvedBody).toEqual({ coffreId: 1 });
  });
});

describe("TreasuryPage — soldes & apports (§13.7, RG-C7)", () => {
  it("affiche les soldes coffre et enregistre un apport en fonds propre", async () => {
    let injected: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/reports/cash", () =>
        HttpResponse.json({
          sessions: [
            { id: 7, status: "CLOSED", theoretical: 50000, counted: 48000, difference: -2000 },
          ],
          coffres: [{ id: 1, name: "Coffre principal", cash: 100000, mobileMoney: 20000, bank: 0 }],
          totalDifference: -2000,
        }),
      ),
      http.get("*/api/v1/capital-injections", () => HttpResponse.json({ results: [] })),
      http.post("*/api/v1/capital-injections", async ({ request }) => {
        injected = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 1, ...injected }, { status: 201 });
      }),
    );

    renderPage(<TreasuryPage />);
    expect(await screen.findByText("Coffre principal")).toBeInTheDocument();
    expect(screen.getByText("Total coffres").nextElementSibling?.textContent).toMatch(/120\s?000/);

    await userEvent.click(screen.getByRole("button", { name: "Nouvel apport" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Montant/), "300000");
    await userEvent.type(within(dialog).getByLabelText("Origine"), "Propriétaire");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Apport enregistré.")).toBeInTheDocument();
    expect(injected).toMatchObject({
      type: "OWNER_EQUITY",
      amount: 300000,
      mode: "CASH",
      sourceName: "Propriétaire",
    });
  });

  it("refuse côté client un prêt sans durée (RG-M10)", async () => {
    server.use(
      http.get("*/api/v1/reports/cash", () =>
        HttpResponse.json({ sessions: [], coffres: [], totalDifference: 0 }),
      ),
      http.get("*/api/v1/capital-injections", () => HttpResponse.json({ results: [] })),
    );
    renderPage(<TreasuryPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Nouvel apport" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Prêt bancaire" }));
    await userEvent.type(within(dialog).getByLabelText(/Montant/), "1000000");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText(/durée en mois obligatoire/)).toBeInTheDocument();
  });
});

describe("AccountingPage — balance & périodes (§13.10, RG-K1/K4)", () => {
  it("affiche la balance équilibrée puis clôture une période", async () => {
    let periods = [
      {
        id: 1,
        uuid: "pe1",
        name: "Exercice 2026",
        startDate: "2026-01-01",
        endDate: "2026-12-31",
        status: "OPEN",
        closedAt: null as string | null,
      },
    ];
    server.use(
      http.get("*/api/v1/accounting/trial-balance", () =>
        HttpResponse.json({
          results: [
            { code: "531", name: "Caisse", type: "ASSET", debit: 4000, credit: 0, balance: 4000 },
            { code: "701", name: "Ventes", type: "INCOME", debit: 0, credit: 4000, balance: -4000 },
          ],
          totalDebit: 4000,
          totalCredit: 4000,
        }),
      ),
      http.get("*/api/v1/accounting-periods", () => HttpResponse.json({ results: periods })),
      http.post("*/api/v1/accounting-periods/1/close", () => {
        periods = [{ ...periods[0], status: "CLOSED", closedAt: "2026-12-31T23:00:00Z" }];
        return HttpResponse.json(periods[0]);
      }),
    );

    renderPage(<AccountingPage />);
    expect(await screen.findByText("Caisse")).toBeInTheDocument();
    expect(screen.getByText(/Balance équilibrée : Σ débit = Σ crédit/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Périodes" }));
    await userEvent.click(await screen.findByRole("button", { name: "Clôturer" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Confirmer la clôture" }));

    expect(await screen.findByText("Période clôturée.")).toBeInTheDocument();
    expect(await screen.findByText("Clôturée")).toBeInTheDocument();
  });
});
