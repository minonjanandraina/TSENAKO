import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { useSession } from "@/auth/session";
import { server } from "@/test/server";

import { api } from "./api";
import { ApiError, errorMessage } from "./errors";

beforeEach(() => {
  useSession.getState().setTokens("access-old", "refresh-old");
});

describe("api — refresh silencieux (rotation des jetons)", () => {
  it("des 401 simultanés partagent un seul refresh et conservent le refresh tourné", async () => {
    const refreshBodies: unknown[] = [];
    server.use(
      http.get("*/api/v1/ping/:n", ({ request }) =>
        request.headers.get("Authorization") === "Bearer access-new"
          ? HttpResponse.json({ ok: true })
          : HttpResponse.json({ detail: "expired" }, { status: 401 }),
      ),
      http.post("*/api/v1/auth/token/refresh", async ({ request }) => {
        refreshBodies.push(await request.json());
        return HttpResponse.json({ access: "access-new", refresh: "refresh-new" });
      }),
    );

    const results = await Promise.all([1, 2, 3].map((n) => api.get(`/ping/${n}`)));
    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    // Un seul appel : sinon les suivants présenteraient un refresh déjà blacklisté.
    expect(refreshBodies).toEqual([{ refresh: "refresh-old" }]);
    expect(useSession.getState().access).toBe("access-new");
    expect(useSession.getState().refresh).toBe("refresh-new");
  });

  it("un refresh refusé vide la session (retour à la connexion)", async () => {
    useSession.getState().setContext({
      user: { username: "u", uuid: "u" },
      company: { id: 1, uuid: "c", name: "C" },
      roles: [],
      privileges: [],
      stores: [],
      storages: [],
      settings: {},
    });
    server.use(
      http.get("*/api/v1/ping", () => HttpResponse.json({}, { status: 401 })),
      http.post("*/api/v1/auth/token/refresh", () =>
        HttpResponse.json({ detail: "Token is blacklisted" }, { status: 401 }),
      ),
    );
    const err = await api.get("/ping").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorMessage(err)).toBe("Session expirée : veuillez vous reconnecter.");
    expect(useSession.getState().access).toBeNull();
    expect(useSession.getState().context).toBeNull();
  });
});

describe("api — erreurs lisibles (§13.1)", () => {
  it("serveur injoignable → message réseau, session conservée", async () => {
    server.use(http.get("*/api/v1/ping", () => HttpResponse.error()));
    const err = await api.get("/ping").catch((e: unknown) => e);
    expect(errorMessage(err)).toBe("Serveur injoignable. Vérifiez la connexion puis réessayez.");
    expect(useSession.getState().access).toBe("access-old");
  });

  it("réponse non JSON (502 d'un proxy) → message générique, sans HTML brut", async () => {
    server.use(
      http.get("*/api/v1/ping", () =>
        HttpResponse.text("<html><body>Bad Gateway</body></html>", { status: 502 }),
      ),
    );
    const err = await api.get("/ping").catch((e: unknown) => e);
    expect(errorMessage(err)).toBe("Erreur du serveur. Réessayez plus tard.");
  });

  it("409 sans message → libellé de conflit ; message précis du serveur prioritaire", async () => {
    server.use(
      http.put("*/api/v1/a", () => HttpResponse.json({ code: "CONFLICT" }, { status: 409 })),
      http.put("*/api/v1/b", () =>
        HttpResponse.json(
          { code: "STOCK_NEGATIVE", rule: "RG-S3", message: "stock 2 < 5" },
          { status: 422 },
        ),
      ),
    );
    expect(errorMessage(await api.put("/a").catch((e: unknown) => e))).toMatch(/^Conflit/);
    // Règle connue : libellé métier traduit (RG-S3).
    expect(errorMessage(await api.put("/b").catch((e: unknown) => e))).toBe(
      "Stock insuffisant pour cette opération.",
    );
  });
});
