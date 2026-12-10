import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { useSession } from "@/auth/session";
import { server } from "@/test/server";

import { createResource, type Entity, refKey } from "./crud";

interface Thing extends Entity {
  name: string;
}
const things = createResource<Thing>("/things");

function authed() {
  useSession.getState().setTokens("access-123", "refresh-123");
}

describe("refKey", () => {
  it("route un nombre vers {id} et une chaîne vers uuid:{uuid}", () => {
    expect(refKey(42)).toBe("42");
    expect(refKey("abc-123")).toBe("uuid:abc-123");
  });
});

describe("createResource", () => {
  it("génère et envoie un uuid v4 à la création (idempotence §13.1)", async () => {
    authed();
    let sent: Record<string, unknown> | undefined;
    server.use(
      http.post("*/api/v1/things", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 1, uuid: sent.uuid, name: sent.name }, { status: 201 });
      }),
    );

    const created = await things.create({ name: "Riz" });
    expect(created.id).toBe(1);
    expect(sent?.name).toBe("Riz");
    expect(sent?.uuid).toMatch(/^[0-9a-f-]{36}$/i); // uuid généré côté client
  });

  it("renvoie updatedAt dans la charge de mise à jour (concurrence optimiste)", async () => {
    authed();
    let sent: Record<string, unknown> | undefined;
    server.use(
      http.put("*/api/v1/things/7", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 7, uuid: "u-7", name: "MAJ" });
      }),
    );

    await things.update(7, { name: "MAJ", updatedAt: "2026-01-01T00:00:00+00:00" });
    expect(sent?.updatedAt).toBe("2026-01-01T00:00:00+00:00");
  });
});
