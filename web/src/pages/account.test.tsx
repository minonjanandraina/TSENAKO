import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { useSession } from "@/auth/session";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";
import { privilegesOf } from "@/test/privileges";

import { ActivatePage } from "./ActivatePage";
import { ChangePasswordPage } from "./ChangePasswordPage";

function setup(initial: string) {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <p>Connexion</p> },
      { path: "/activate", element: <ActivatePage /> },
      {
        element: <ProtectedRoute />,
        children: [
          { path: "/", element: <p>Accueil</p> },
          { path: "/sales", element: <p>Ventes</p> },
          { path: "/password", element: <ChangePasswordPage /> },
        ],
      },
    ],
    { initialEntries: [initial] },
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
      <Toaster />
    </QueryClientProvider>,
  );
  return router;
}

describe("Activation d'un compte invité", () => {
  it("vérifie le lien, impose la confirmation, active puis propose la connexion", async () => {
    let sent: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/auth/activate", ({ request }) => {
        const url = new URL(request.url);
        return url.searchParams.get("token") === "t-ok"
          ? HttpResponse.json({ username: "rasoa@example.com", email: "rasoa@example.com" })
          : HttpResponse.json({ code: "INVALID_LINK", message: "lien invalide" }, { status: 400 });
      }),
      http.post("*/api/v1/auth/activate", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ username: "rasoa@example.com" });
      }),
    );
    setup("/activate?uid=Mw&token=t-ok");
    expect(await screen.findByText("rasoa@example.com")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Mot de passe"), "secret123");
    await userEvent.type(screen.getByLabelText("Confirmer le mot de passe"), "autre1234");
    await userEvent.click(screen.getByRole("button", { name: "Activer mon compte" }));
    expect(
      await screen.findByText("Les deux mots de passe ne correspondent pas."),
    ).toBeInTheDocument();
    expect(sent).toBeUndefined();

    await userEvent.clear(screen.getByLabelText("Confirmer le mot de passe"));
    await userEvent.type(screen.getByLabelText("Confirmer le mot de passe"), "secret123");
    await userEvent.click(screen.getByRole("button", { name: "Activer mon compte" }));
    expect(await screen.findByText(/Votre compte est activé/)).toBeInTheDocument();
    expect(sent).toEqual({ uid: "Mw", token: "t-ok", password: "secret123" });
    expect(screen.getByRole("link", { name: "Se connecter" })).toBeInTheDocument();
  });

  it("lien invalide ou expiré : message clair, pas de formulaire", async () => {
    server.use(
      http.get("*/api/v1/auth/activate", () =>
        HttpResponse.json({ code: "INVALID_LINK", message: "lien invalide" }, { status: 400 }),
      ),
    );
    setup("/activate?uid=Mw&token=perime");
    expect(await screen.findByText(/invalide, déjà utilisé ou expiré/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Mot de passe")).toBeNull();
  });
});

describe("Changement de mot de passe imposé", () => {
  it("redirige vers /password, puis libère l'application une fois changé", async () => {
    const context = {
      user: { username: "caisse1", uuid: "u" },
      company: { id: 1, uuid: "c", name: "Boutique" },
      roles: ["CASHIER"],
      privileges: privilegesOf("CASHIER"),
      mustChangePassword: true,
      stores: [],
      storages: [],
      settings: {},
    };
    useSession.getState().setTokens("a", "r");
    useSession.getState().setContext(context);
    let body: Record<string, unknown> | undefined;
    server.use(
      http.put("*/api/v1/auth/me/password", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ status: "ok" });
      }),
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ ...context, mustChangePassword: false }),
      ),
    );
    const router = setup("/sales");
    expect(router.state.location.pathname).toBe("/password");
    expect(await screen.findByText(/réinitialisé par l'administrateur/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Mot de passe provisoire"), "provisoire1");
    await userEvent.type(screen.getByLabelText(/^Nouveau mot de passe/), "m0n-propre");
    await userEvent.type(screen.getByLabelText("Confirmer le nouveau mot de passe"), "m0n-propre");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Accueil")).toBeInTheDocument();
    expect(body).toEqual({ oldPassword: "provisoire1", newPassword: "m0n-propre" });
    await router.navigate("/sales");
    expect(await screen.findByText("Ventes")).toBeInTheDocument();
  });
});
