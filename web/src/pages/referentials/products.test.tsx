import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { today } from "@/lib/resources";
import { privilegesOf } from "@/test/privileges";
import { server } from "@/test/server";

import { ProductsPage } from "./ProductsPage";

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [{ id: 1, uuid: "s-1", name: "PDV 1" }],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: {},
};

function page<T>(results: T[]) {
  return { count: results.length, next: null, previous: null, results };
}

const TYPES = page([
  { id: 3, uuid: "t3", name: "Épicerie", code: "EPI", parent: null, insertDate: null },
]);
const RIZ = {
  id: 1,
  uuid: "p1",
  name: "Riz",
  code: "R1",
  unit: "KG",
  barcode: null,
  photo: null,
  minStock: null,
  productType: 3,
  company: 1,
  insertDate: "2026-01-01",
  updatedAt: "2026-01-01T00:00:00Z",
};
const PRICE = {
  id: 10,
  uuid: "pp10",
  product: 1,
  initPrice: 800,
  retailSalesAmount: 1000,
  retailPriceMax: 1200,
  wholesalePrice: 900,
  dateValidFrom: "2026-01-01",
  dateValidTo: null,
  isActive: true,
  insertDate: "2026-01-01",
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ProductsPage />
      <Toaster />
    </QueryClientProvider>,
  );
}

function setPhotoRequired(on: boolean) {
  useSession
    .getState()
    .setContext({ ...OWNER, settings: on ? { REQUIRE_PRODUCT_PHOTO: "1" } : {} });
}

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  setPhotoRequired(false);
  server.use(
    http.get("*/api/v1/product-types", () => HttpResponse.json(TYPES)),
    http.get("*/api/v1/product-parameters", () => HttpResponse.json(page([PRICE]))),
  );
});

async function fillProduct(dialog: HTMLElement) {
  await userEvent.type(within(dialog).getByLabelText(/^Code\s*\*$/), "S1");
  await userEvent.type(within(dialog).getByLabelText(/^Nom/), "Sucre");
  await userEvent.selectOptions(within(dialog).getByLabelText(/^Catégorie/), "3");
}

describe("Produits — création avec prix obligatoires (RG-P9) et photo (RG-P8)", () => {
  it("exige les prix (sauf le gros) et les envoie avec le produit", async () => {
    let body: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.post("*/api/v1/products", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...RIZ, id: 2, uuid: "p2", name: "Sucre" }, { status: 201 });
      }),
    );
    renderPage();
    expect(await screen.findByText("Riz")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Nouveau produit" }));
    const dialog = await screen.findByRole("dialog");
    // Fiche large, groupée par sections comme dans un ERP.
    expect(dialog).toHaveClass("modal-wide");
    for (const title of [
      "Identification",
      "Classement",
      "Stock",
      "Tarifs de vente",
      "Achat",
      "Photo",
    ])
      expect(within(dialog).getByRole("group", { name: title })).toBeInTheDocument();
    await fillProduct(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le produit" }));
    expect(within(dialog).getAllByText("Champ obligatoire.")).toHaveLength(3); // détail, max, achat
    expect(body).toBeUndefined();

    await userEvent.type(within(dialog).getByLabelText(/^Prix de vente détail/), "1500");
    await userEvent.type(within(dialog).getByLabelText(/^Prix détail maximum/), "1200");
    await userEvent.type(within(dialog).getByLabelText(/^Prix d'achat de référence/), "1100");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le produit" }));
    expect(
      within(dialog).getByText(/ne peut pas dépasser le prix détail maximum/),
    ).toBeInTheDocument();

    const max = within(dialog).getByLabelText(/^Prix détail maximum/);
    await userEvent.clear(max);
    await userEvent.type(max, "1800");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le produit" }));
    expect(await screen.findByText("Produit créé avec son prix.")).toBeInTheDocument();
    expect(body).toMatchObject({
      code: "S1",
      name: "Sucre",
      productType: 3,
      unit: "PIECE",
      prices: {
        retailSalesAmount: 1500,
        retailPriceMax: 1800,
        initPrice: 1100,
        wholesalePrice: null,
      },
    });
  });

  it("bloque la création sans photo quand REQUIRE_PRODUCT_PHOTO = 1, puis l'envoie", async () => {
    setPhotoRequired(true);
    let created = false;
    let uploaded = false;
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.post("*/api/v1/products", () => {
        created = true;
        return HttpResponse.json({ ...RIZ, id: 2, uuid: "p2", name: "Sucre" }, { status: 201 });
      }),
      http.put("*/api/v1/media/product/p2", () => {
        uploaded = true;
        return HttpResponse.json({ path: "product/p2" }, { status: 201 });
      }),
    );
    renderPage();
    expect(await screen.findByText("manquante")).toBeInTheDocument(); // Riz sans photo
    await userEvent.click(screen.getByRole("button", { name: "Nouveau produit" }));
    const dialog = await screen.findByRole("dialog");
    await fillProduct(dialog);
    await userEvent.type(within(dialog).getByLabelText(/^Prix de vente détail/), "1000");
    await userEvent.type(within(dialog).getByLabelText(/^Prix détail maximum/), "1200");
    await userEvent.type(within(dialog).getByLabelText(/^Prix d'achat de référence/), "800");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le produit" }));
    expect(within(dialog).getByText(/Photo obligatoire/)).toBeInTheDocument();
    expect(created).toBe(false);

    const file = new File(["img"], "sucre.jpg", { type: "image/jpeg" });
    await userEvent.upload(within(dialog).getByLabelText("Photo du produit"), file);
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le produit" }));
    await waitFor(() => expect(created && uploaded).toBe(true));
    expect((await screen.findAllByText("Produit créé avec son prix.")).length).toBeGreaterThan(0);
  });
});

describe("Produits — prix versionnés avec historique (RG-P6)", () => {
  it("affiche l'historique et crée une nouvelle version pré-remplie", async () => {
    let sent: Record<string, unknown> | undefined;
    const old = {
      ...PRICE,
      id: 9,
      retailSalesAmount: 900,
      dateValidFrom: "2025-06-01",
      dateValidTo: "2025-12-31",
    };
    server.use(
      http.get("*/api/v1/products", () => HttpResponse.json(page([RIZ]))),
      http.get("*/api/v1/products/1/prices", () =>
        HttpResponse.json({ current: 10, results: [PRICE, old] }),
      ),
      http.post("*/api/v1/products/1/prices", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        const next = { ...PRICE, id: 11, retailSalesAmount: 1100, dateValidFrom: today() };
        return HttpResponse.json(
          { current: 11, results: [next, { ...PRICE, isActive: false }, old] },
          { status: 201 },
        );
      }),
    );
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Prix" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("En vigueur")).toBeInTheDocument();
    expect(within(dialog).getByText("Clôturé")).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: "Modifier le prix" }));
    const retail = within(dialog).getByLabelText(/^Prix de vente détail/);
    expect(retail).toHaveValue("1000"); // pré-rempli avec le prix en vigueur
    await userEvent.clear(retail);
    await userEvent.type(retail, "1100");
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Enregistrer le nouveau prix" }),
    );

    expect(await screen.findByText(/Nouveau prix enregistré/)).toBeInTheDocument();
    expect(sent).toMatchObject({
      retailSalesAmount: 1100,
      retailPriceMax: 1200,
      initPrice: 800,
      wholesalePrice: 900,
    });
    expect(sent?.effectiveDate).toBe(today());
    expect(await within(dialog).findByText("Remplacé")).toBeInTheDocument();
  });
});
