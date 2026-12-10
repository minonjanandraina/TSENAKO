import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import { CustomersPage } from "./CustomersPage";
import { privilegesOf } from "@/test/privileges";

interface Row {
  id: number;
  uuid: string;
  name: string;
  phone: string | null;
  creditLimit: number | null;
}

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [{ id: 1, uuid: "s-1", name: "PDV 1" }],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: {},
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CustomersPage />
      <Toaster />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("CustomersPage — parcours CRUD (§13.1)", () => {
  it("liste, crée un client et affiche un toast de succès", async () => {
    const db: Row[] = [
      { id: 1, uuid: "cu-1", name: "Rakoto", phone: "+261340000000", creditLimit: 50000 },
    ];
    server.use(
      http.get("*/api/v1/customers", () =>
        HttpResponse.json({ count: db.length, next: null, previous: null, results: db }),
      ),
      http.post("*/api/v1/customers", async ({ request }) => {
        const body = (await request.json()) as { uuid: string; name: string };
        const row = { id: 2, uuid: body.uuid, name: body.name, phone: null, creditLimit: null };
        db.push(row);
        return HttpResponse.json(row, { status: 201 });
      }),
    );

    renderPage();
    expect(await screen.findByText("Rakoto")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Nouveau client" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Nom/), "Rasoa");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Création effectuée.")).toBeInTheDocument();
    expect(await screen.findByText("Rasoa")).toBeInTheDocument();
  });

  it("refuse une mise à jour périmée (409) et affiche l'erreur", async () => {
    const db = [{ id: 1, uuid: "cu-1", name: "Rakoto", phone: null, creditLimit: null }];
    server.use(
      http.get("*/api/v1/customers", () =>
        HttpResponse.json({ count: db.length, next: null, previous: null, results: db }),
      ),
      http.put("*/api/v1/customers/1", () =>
        HttpResponse.json(
          { code: "CONFLICT", message: "updatedAt périmé : relire avant de modifier" },
          { status: 409 },
        ),
      ),
    );

    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Éditer" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.clear(within(dialog).getByLabelText(/Nom/));
    await userEvent.type(within(dialog).getByLabelText(/Nom/), "Rakotomalala");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText(/périmé/)).toBeInTheDocument();
  });

  it("supprime logiquement un client après confirmation", async () => {
    const db = [{ id: 1, uuid: "cu-1", name: "Rakoto", phone: null, creditLimit: null }];
    let deleted = false;
    vi.spyOn(window, "confirm").mockReturnValue(true);
    server.use(
      http.get("*/api/v1/customers", () =>
        HttpResponse.json({
          count: db.length,
          next: null,
          previous: null,
          results: deleted ? [] : db,
        }),
      ),
      http.delete("*/api/v1/customers/1", () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );

    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    expect(await screen.findByText("Élément supprimé.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByText("Aucun élément.")).toBeInTheDocument(),
    );
  });
});
