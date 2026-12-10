import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/errors";

import { login } from "./api";
import { useSession } from "./session";

describe("auth.login", () => {
  it("stocke les jetons et le contexte au succès", async () => {
    const context = await login("owner", "ok");
    expect(context.company.name).toBe("Boutique Démo");

    const state = useSession.getState();
    expect(state.access).toBe("access-123");
    expect(state.refresh).toBe("refresh-123");
    expect(state.context?.roles).toEqual(["OWNER"]);
    expect(state.activeStoreId).toBe(1); // 1er PDV sélectionné par défaut
  });

  it("remonte une ApiError 401 sur mauvais identifiants", async () => {
    await expect(login("owner", "bad")).rejects.toBeInstanceOf(ApiError);
    expect(useSession.getState().access).toBeNull();
  });
});
