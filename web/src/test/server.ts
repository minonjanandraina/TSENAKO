import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { privilegesOf } from "@/test/privileges";

// Handlers par défaut : auth minimal. Chaque test peut surcharger via server.use(...).
export const handlers = [
  http.post("*/api/v1/auth/token", async ({ request }) => {
    const body = (await request.json()) as { username: string; password: string };
    if (body.username === "owner" && body.password === "ok") {
      return HttpResponse.json({ access: "access-123", refresh: "refresh-123" });
    }
    return HttpResponse.json(
      { detail: "No active account found with the given credentials" },
      { status: 401 },
    );
  }),
  http.get("*/api/v1/auth/me", () =>
    HttpResponse.json({
      user: { username: "owner", uuid: "u-1" },
      company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
      roles: ["OWNER"],
      privileges: privilegesOf("OWNER"),
      stores: [{ id: 1, uuid: "s-1", name: "PDV 1" }],
      storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
      settings: {},
    }),
  ),
  // Catégories (filtre du catalogue produit) : vide par défaut.
  http.get("*/api/v1/product-types", () =>
    HttpResponse.json({ count: 0, next: null, previous: null, results: [] }),
  ),
];

export const server = setupServer(...handlers);
