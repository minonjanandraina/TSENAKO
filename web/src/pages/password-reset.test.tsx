import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { server } from "@/test/server";

import { ForgotPasswordPage } from "./ForgotPasswordPage";
import { ResetPasswordPage } from "./ResetPasswordPage";

function setup(initial: string) {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <p>Connexion</p> },
      { path: "/forgot-password", element: <ForgotPasswordPage /> },
      { path: "/reset-password", element: <ResetPasswordPage /> },
    ],
    { initialEntries: [initial] },
  );
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("Mot de passe oublié", () => {
  it("demande le lien puis confirme l'envoi sans dire si le compte existe", async () => {
    let sent: unknown = null;
    server.use(
      http.post("*/api/v1/auth/password/forgot", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ status: "ok" });
      }),
    );
    setup("/forgot-password");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Email"), " soa@example.com ");
    await user.click(screen.getByRole("button", { name: "Recevoir le lien" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Si un compte existe pour soa@example.com",
    );
    expect(sent).toEqual({ email: "soa@example.com" });
  });

  it("lien valide : impose la confirmation puis change le mot de passe", async () => {
    let posted: unknown = null;
    server.use(
      http.get("*/api/v1/auth/password/reset", () =>
        HttpResponse.json({ username: "soa@example.com", email: "soa@example.com" }),
      ),
      http.post("*/api/v1/auth/password/reset", async ({ request }) => {
        posted = await request.json();
        return HttpResponse.json({ username: "soa@example.com" });
      }),
    );
    setup("/reset-password?uid=Mw&token=t-ok");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Nouveau mot de passe"), "nouveaumdp1");
    await user.type(screen.getByLabelText("Confirmer le mot de passe"), "autre-chose");
    await user.click(screen.getByRole("button", { name: "Changer mon mot de passe" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ne correspondent pas");
    expect(posted).toBeNull();

    await user.clear(screen.getByLabelText("Confirmer le mot de passe"));
    await user.type(screen.getByLabelText("Confirmer le mot de passe"), "nouveaumdp1");
    await user.click(screen.getByRole("button", { name: "Changer mon mot de passe" }));
    expect(await screen.findByRole("status")).toHaveTextContent("mot de passe est changé");
    expect(posted).toEqual({ uid: "Mw", token: "t-ok", password: "nouveaumdp1" });
  });

  it("lien expiré : message et proposition d'un nouveau lien", async () => {
    server.use(
      http.get("*/api/v1/auth/password/reset", () =>
        HttpResponse.json({ code: "INVALID_LINK", message: "lien expiré" }, { status: 400 }),
      ),
    );
    setup("/reset-password?uid=Mw&token=perime");
    expect(await screen.findByRole("alert")).toHaveTextContent("invalide, déjà utilisé ou expiré");
    expect(screen.getByRole("link", { name: "Demander un nouveau lien" })).toBeInTheDocument();
  });
});
