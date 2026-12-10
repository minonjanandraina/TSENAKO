import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import { NewReplenishmentPage } from "./NewReplenishmentPage";
import { NewStockCountPage } from "./NewStockCountPage";
import { NewTransferPage } from "./NewTransferPage";
import { ReplenishmentDetailPage } from "./ReplenishmentDetailPage";
import { ReplenishmentsPage } from "./ReplenishmentsPage";
import { StockCountDetailPage } from "./StockCountDetailPage";
import { StockCountsPage } from "./StockCountsPage";
import { StockPage } from "./StockPage";
import { TransferDetailPage } from "./TransferDetailPage";
import { TransfersPage } from "./TransfersPage";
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

const STORAGES = page([{ id: 1, uuid: "st1", name: "Dépôt central", code: "D1", address: "x", level: 1, parent: null, company: 1, insertDate: null }]);
const PRODUCTS = page([{ id: 1, uuid: "p1", name: "Riz", code: "R1", unit: "KG", barcode: null, photo: null, minStock: null, productType: 1, company: 1, insertDate: "2026-01-01" }]);

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("StockPage — ajustement (§13.3, RG-S7)", () => {
  it("enregistre un ajustement de sortie avec motif", async () => {
    let body: { storageId: number; productId: number; direction: string; quantity: number; note: string } | undefined;
    server.use(
      http.get("*/api/v1/reports/stock", () => HttpResponse.json({ totalValuation: 0, belowThreshold: [], results: [] })),
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.post("*/api/v1/stock-movements/adjustments", async ({ request }) => {
        body = (await request.json()) as typeof body;
        return HttpResponse.json({ id: 1 }, { status: 201 });
      }),
    );

    renderPage(<StockPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Ajuster" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Dépôt/), "1");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Produit/), "1");
    await userEvent.selectOptions(within(dialog).getByLabelText(/Sens/), "OUT");
    await userEvent.type(within(dialog).getByLabelText(/Quantité/), "3");
    await userEvent.type(within(dialog).getByLabelText(/Motif/), "Casse");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Opération enregistrée.")).toBeInTheDocument();
    expect(body).toEqual({ storageId: 1, productId: 1, direction: "OUT", quantity: 3, note: "Casse" });
  });
});

/** Rend les écrans Inventaire / Réappro / Transferts avec leurs vraies routes (liste → saisie → détail). */
function renderStockRoutes(path: string) {
  return renderPage(
    <Routes>
      <Route path="/stock-counts" element={<StockCountsPage />} />
      <Route path="/stock-counts/new" element={<NewStockCountPage />} />
      <Route path="/stock-counts/:id" element={<StockCountDetailPage />} />
      <Route path="/replenishments" element={<ReplenishmentsPage />} />
      <Route path="/replenishments/new" element={<NewReplenishmentPage />} />
      <Route path="/replenishments/:id" element={<ReplenishmentDetailPage />} />
      <Route path="/transfers" element={<TransfersPage />} />
      <Route path="/transfers/new" element={<NewTransferPage />} />
      <Route path="/transfers/:id" element={<TransferDetailPage />} />
      <Route path="/transfers/:id/edit" element={<NewTransferPage />} />
    </Routes>,
    path,
  );
}

const COUNT_DRAFT = {
  id: 3, uuid: "sc3", storage: 1, reference: null, status: "DRAFT", countDate: "2026-11-26", note: null,
  lines: [{ id: 30, uuid: "cl30", product: 1, theoreticalQty: null, countedQty: 42, difference: null }],
};

describe("Inventaire (§13.3, RG-S6)", () => {
  it("saisit un comptage depuis le catalogue, avec théorique et écart indicatifs, puis ouvre le détail", async () => {
    let body: { storageId: number; lines: { productId: number; countedQty: number }[] } | undefined;
    server.use(
      http.get("*/api/v1/stock-counts", () => HttpResponse.json(page([]))),
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/stocks", () =>
        HttpResponse.json({ results: [{ storageId: 1, productId: 1, quantity: 40, avgCost: 1000 }] }),
      ),
      http.post("*/api/v1/stock-counts", async ({ request }) => {
        body = (await request.json()) as typeof body;
        return HttpResponse.json(COUNT_DRAFT, { status: 201 });
      }),
      http.get("*/api/v1/stock-counts/3", () => HttpResponse.json(COUNT_DRAFT)),
    );

    renderStockRoutes("/stock-counts");
    await userEvent.click(await screen.findByRole("button", { name: "Nouvel inventaire" }));
    await userEvent.selectOptions(await screen.findByLabelText(/Dépôt/), "1");
    // « Tout le stock du dépôt » ajoute les produits en stock (inventaire complet).
    const addAll = screen.getByRole("button", { name: "Tout le stock du dépôt" });
    await waitFor(() => expect(addAll).toBeEnabled());
    await userEvent.click(addAll);
    expect(await screen.findByText("Théorique : 40")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Compté — Riz"), "42");
    expect(screen.getByTitle("Écart estimé")).toHaveTextContent("+2");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer en brouillon" }));

    expect(await screen.findByText("Inventaire créé (brouillon).")).toBeInTheDocument();
    expect(body).toEqual({ storageId: 1, lines: [{ productId: 1, countedQty: 42 }] });
    expect(await screen.findByRole("heading", { name: /Inventaire brouillon #3/ })).toBeInTheDocument();
  });

  it("valide un inventaire en brouillon depuis son détail", async () => {
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/stocks", () => HttpResponse.json({ results: [] })),
      http.get("*/api/v1/stock-counts", () => HttpResponse.json(page([COUNT_DRAFT]))),
      http.get("*/api/v1/stock-counts/3", () => HttpResponse.json(COUNT_DRAFT)),
      http.post("*/api/v1/stock-counts/3/validate", () => HttpResponse.json({ ...COUNT_DRAFT, status: "VALIDATED" })),
    );

    renderStockRoutes("/stock-counts");
    await userEvent.click(await screen.findByText("— (brouillon #3)"));
    await userEvent.click(await screen.findByRole("button", { name: "Valider l'inventaire" }));
    expect(await screen.findByText(/Inventaire validé/)).toBeInTheDocument();
  });
});

describe("StockPage — alertes stock bas (lien /stock?low=1)", () => {
  it("n'affiche que les produits sous le seuil quand l'URL porte low=1", async () => {
    const products2 = page([
      ...PRODUCTS.results,
      { ...PRODUCTS.results[0], id: 2, uuid: "p2", name: "Sucre", code: "S1" },
    ]);
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/products", () => HttpResponse.json(products2)),
      http.get("*/api/v1/reports/stock", () =>
        HttpResponse.json({
          totalValuation: 30000,
          belowThreshold: [{ storageId: 1, productId: 2, quantity: 1, minStock: 5 }],
          results: [
            { storageId: 1, productId: 1, quantity: 20, avgCost: 1000, valuation: 20000 },
            { storageId: 1, productId: 2, quantity: 1, avgCost: 10000, valuation: 10000 },
          ],
        }),
      ),
    );

    renderPage(<StockPage />, "/stock?low=1");
    expect(await screen.findByText("Sucre")).toBeInTheDocument();
    expect(screen.queryByText("Riz")).not.toBeInTheDocument();
    expect(screen.getByTitle("Sous le seuil (min. 5)")).toBeInTheDocument();

    // Décocher le filtre réaffiche tout le stock.
    await userEvent.click(screen.getByLabelText("Sous le seuil uniquement"));
    expect(await screen.findByText("Riz")).toBeInTheDocument();
  });
});

describe("Réappro — cycle complet (§13.3, RG-S8)", () => {
  it("crée et soumet une demande, l'approuve dans le détail puis la satisfait", async () => {
    const storages2 = page([
      ...STORAGES.results,
      { ...STORAGES.results[0], id: 2, uuid: "st2", name: "Boutique", code: "D2", parent: 1, level: 2 },
    ]);
    let created: { requesterStorageId: number; supplierStorageId: number; lines: unknown[] } | undefined;
    let approved: { approvedQuantities?: Record<string, number> } | undefined;
    let req: Record<string, unknown> | null = null;
    const setStatus = (status: string) => {
      req = { ...(req as Record<string, unknown>), status };
      return HttpResponse.json(req);
    };
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(storages2)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/stocks", ({ request }) => {
        const sid = new URL(request.url).searchParams.get("storageId");
        return HttpResponse.json({
          results: [{ storageId: Number(sid), productId: 1, quantity: sid === "1" ? 10 : 0, avgCost: 1000 }],
        });
      }),
      http.get("*/api/v1/replenishments", () => HttpResponse.json(page(req ? [req] : []))),
      http.get("*/api/v1/replenishments/4", () => HttpResponse.json(req)),
      http.post("*/api/v1/replenishments", async ({ request }) => {
        created = (await request.json()) as typeof created;
        req = {
          id: 4, uuid: "rp4", requesterStorage: 2, supplierStorage: 1, reference: null, status: "DRAFT",
          requestDate: "2026-12-07", note: null,
          lines: [{ id: 40, uuid: "rl40", product: 1, quantityRequested: 3, quantityApproved: null }],
        };
        return HttpResponse.json(req, { status: 201 });
      }),
      http.post("*/api/v1/replenishments/4/submit", () => setStatus("REQUESTED")),
      http.post("*/api/v1/replenishments/4/approve", async ({ request }) => {
        approved = (await request.json()) as typeof approved;
        return setStatus("APPROVED");
      }),
      http.post("*/api/v1/replenishments/4/fulfill", () => {
        req = { ...(req as Record<string, unknown>), status: "FULFILLED" };
        return HttpResponse.json({ ...req, transferId: 9 });
      }),
      http.get("*/api/v1/transfers/9", () =>
        HttpResponse.json({
          id: 9, uuid: "t9", sourceStorage: 1, destinationStorage: 2, replenishmentRequest: 4,
          reference: null, status: "PREPARATION", transferDate: "2026-12-10", note: "Réappro RA-1",
          sentAt: null, receivedAt: null,
          lines: [{ id: 90, uuid: "tl90", product: 1, quantitySent: 2, quantityReceived: null, unitCost: null }],
        }),
      ),
    );

    renderStockRoutes("/replenishments");
    await userEvent.click(await screen.findByRole("button", { name: "Nouvelle demande" }));
    await userEvent.selectOptions(await screen.findByLabelText(/Dépôt demandeur/), "2");
    await userEvent.selectOptions(screen.getByLabelText(/Dépôt fournisseur/), "1");
    // Un clic sur la tuile ajoute 1 ; un second clic incrémente (comme le panier de vente).
    const tile = await screen.findByRole("button", { name: /Riz.*dispo : 10/ });
    await userEvent.click(tile);
    await userEvent.click(tile);
    expect(screen.getByLabelText("Demandé — Riz")).toHaveValue("2");
    await userEvent.clear(screen.getByLabelText("Demandé — Riz"));
    await userEvent.type(screen.getByLabelText("Demandé — Riz"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Créer et soumettre" }));

    expect(await screen.findByText("Demande créée et soumise.")).toBeInTheDocument();
    expect(created).toEqual({ requesterStorageId: 2, supplierStorageId: 1, lines: [{ productId: 1, quantityRequested: 3 }] });

    // Détail : approbation en place, quantité pré-remplie avec la demande.
    await userEvent.click(await screen.findByRole("button", { name: "Approuver" }));
    const approvedQty = screen.getByLabelText("Approuvé — Riz");
    expect(approvedQty).toHaveValue("3");
    await userEvent.clear(approvedQty);
    await userEvent.type(approvedQty, "2");
    await userEvent.click(screen.getByRole("button", { name: "Confirmer l'approbation" }));
    expect(await screen.findByText("Demande approuvée.")).toBeInTheDocument();
    expect(approved?.approvedQuantities).toEqual({ "40": 2 });

    // Satisfaire crée le transfert en préparation (RG-S10) et ouvre son détail.
    await userEvent.click(await screen.findByRole("button", { name: "Satisfaire (créer le transfert)" }));
    expect(await screen.findByText(/Transfert créé \(en préparation\)/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: /Transfert en préparation #9/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Demande de réappro" })).toHaveAttribute("href", "/replenishments/4");
  });

  it("filtre la liste par statut", async () => {
    const base = { uuid: "x", requesterStorage: 1, supplierStorage: 1, requestDate: "2026-12-07", note: null, lines: [] };
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(STORAGES)),
      http.get("*/api/v1/replenishments", () =>
        HttpResponse.json(page([
          { ...base, id: 1, reference: "R-1", status: "REQUESTED" },
          { ...base, id: 2, reference: "R-2", status: "FULFILLED" },
        ])),
      ),
    );
    renderStockRoutes("/replenishments");
    expect(await screen.findByText("R-2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "À approuver (1)" }));
    expect(screen.getByText("R-1")).toBeInTheDocument();
    expect(screen.queryByText("R-2")).not.toBeInTheDocument();
  });
});

describe("Transferts entre dépôts (RG-S10)", () => {
  const storages2 = page([
    ...STORAGES.results,
    { ...STORAGES.results[0], id: 2, uuid: "st2", name: "Boutique", code: "D2", parent: 1, level: 2 },
  ]);

  it("prépare depuis le catalogue, envoie, puis réceptionne avec une perte motivée", async () => {
    let created: Record<string, unknown> | undefined;
    let received: { receivedQuantities?: Record<string, number>; lossReason?: string } | undefined;
    let tr: Record<string, unknown> | null = null;
    const setStatus = (status: string, extra: Record<string, unknown> = {}) => {
      tr = { ...(tr as Record<string, unknown>), status, ...extra };
      return HttpResponse.json(tr);
    };
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(storages2)),
      http.get("*/api/v1/products", () => HttpResponse.json(PRODUCTS)),
      http.get("*/api/v1/stocks", ({ request }) => {
        const sid = new URL(request.url).searchParams.get("storageId");
        return HttpResponse.json({
          results: sid === "1" ? [{ storageId: 1, productId: 1, quantity: 10, avgCost: 600 }] : [],
        });
      }),
      http.get("*/api/v1/transfers", () => HttpResponse.json(page(tr ? [tr] : []))),
      http.get("*/api/v1/transfers/5", () => HttpResponse.json(tr)),
      http.post("*/api/v1/transfers", async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        tr = {
          id: 5, uuid: "t5", sourceStorage: 1, destinationStorage: 2, replenishmentRequest: null,
          reference: null, status: "PREPARATION", transferDate: "2026-12-10", note: "Réassort",
          sentAt: null, receivedAt: null,
          lines: [{ id: 50, uuid: "tl50", product: 1, quantitySent: 4, quantityReceived: null, unitCost: null }],
        };
        return HttpResponse.json(tr, { status: 201 });
      }),
      http.post("*/api/v1/transfers/5/send", () =>
        setStatus("SENT", { reference: "TR-000001", sentAt: "2026-12-10T09:00:00Z" }),
      ),
      http.post("*/api/v1/transfers/5/receive", async ({ request }) => {
        received = (await request.json()) as typeof received;
        return setStatus("RECEIVED", { receivedAt: "2026-12-11T09:00:00Z" });
      }),
    );

    renderStockRoutes("/transfers");
    await userEvent.click(await screen.findByRole("button", { name: "Nouveau transfert" }));
    await screen.findAllByRole("option", { name: /Boutique/ }); // dépôts chargés
    await userEvent.selectOptions(screen.getByLabelText(/Dépôt source/), "1");
    await userEvent.selectOptions(screen.getByLabelText(/Dépôt destination/), "2");
    await userEvent.click(await screen.findByRole("button", { name: /Riz.*dispo : 10/ }));
    const qty = screen.getByLabelText("Quantité — Riz");
    await userEvent.clear(qty);
    await userEvent.type(qty, "12");
    // Envoyer au-delà du disponible : bloqué côté client (stock négatif interdit).
    await userEvent.click(screen.getByRole("button", { name: "Créer et envoyer" }));
    expect(await screen.findByText(/supérieure au stock du dépôt source/)).toBeInTheDocument();
    expect(created).toBeUndefined();

    await userEvent.clear(qty);
    await userEvent.type(qty, "4");
    await userEvent.type(screen.getByLabelText("Note"), "Réassort");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer en préparation" }));
    expect(await screen.findByText("Transfert enregistré (en préparation).")).toBeInTheDocument();
    expect(created).toEqual({
      sourceStorageId: 1,
      destinationStorageId: 2,
      lines: [{ productId: 1, quantity: 4 }],
      note: "Réassort",
    });

    // Détail : envoi (le stock sort du dépôt source).
    expect(await screen.findByRole("heading", { name: /Transfert en préparation #5/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Envoyer" }));
    expect(await screen.findByText(/Transfert envoyé/)).toBeInTheDocument();

    // Réception en place : 3 reçus sur 4 → motif de perte exigé.
    await userEvent.click(await screen.findByRole("button", { name: "Réceptionner" }));
    const got = screen.getByLabelText("Reçu — Riz");
    expect(got).toHaveValue("4");
    await userEvent.clear(got);
    await userEvent.type(got, "3");
    const confirm = screen.getByRole("button", { name: "Confirmer la réception" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Motif de la perte/), "casse");
    await userEvent.click(confirm);
    expect(await screen.findByText(/Transfert réceptionné/)).toBeInTheDocument();
    expect(received).toEqual({ receivedQuantities: { "50": 3 }, lossReason: "casse" });
  });

  it("filtre la liste par statut", async () => {
    const base = {
      uuid: "x", sourceStorage: 1, destinationStorage: 2, replenishmentRequest: null,
      transferDate: "2026-12-10", note: null, sentAt: null, receivedAt: null, lines: [],
    };
    server.use(
      http.get("*/api/v1/storages", () => HttpResponse.json(storages2)),
      http.get("*/api/v1/transfers", () =>
        HttpResponse.json(page([
          { ...base, id: 1, reference: "TR-1", status: "SENT" },
          { ...base, id: 2, reference: "TR-2", status: "RECEIVED" },
        ])),
      ),
    );
    renderStockRoutes("/transfers");
    expect(await screen.findByText("TR-2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "À réceptionner (1)" }));
    expect(screen.getByText("TR-1")).toBeInTheDocument();
    expect(screen.queryByText("TR-2")).not.toBeInTheDocument();
  });
});
