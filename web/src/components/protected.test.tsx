import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { describe, expect, it } from "vitest";

import "@/i18n";
import { LoginPage } from "@/pages/LoginPage";

import { ProtectedRoute } from "./ProtectedRoute";

function setup(initial: string) {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <LoginPage /> },
      {
        element: <ProtectedRoute />,
        children: [
          { path: "/", element: <p>Accueil</p> },
          { path: "/stock", element: <p>Écran stock</p> },
        ],
      },
    ],
    { initialEntries: [initial] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

describe("ProtectedRoute + LoginPage", () => {
  it("après reconnexion, revient à la page demandée (filtres compris)", async () => {
    const router = setup("/stock?low=1");
    expect(router.state.location.pathname).toBe("/login");
    await userEvent.type(screen.getByLabelText(/identifiant/i), "owner");
    await userEvent.type(screen.getByLabelText(/mot de passe/i), "ok");
    await userEvent.click(screen.getByRole("button"));
    expect(await screen.findByText("Écran stock")).toBeInTheDocument();
    expect(router.state.location.search).toBe("?low=1");
  });

  it("identifiants refusés : message en français (pas le « detail » DRF anglais)", async () => {
    setup("/");
    await userEvent.type(screen.getByLabelText(/identifiant/i), "owner");
    await userEvent.type(screen.getByLabelText(/mot de passe/i), "bad");
    await userEvent.click(screen.getByRole("button"));
    expect(await screen.findByText(/Identifiant ou mot de passe incorrect/)).toBeInTheDocument();
    expect(screen.queryByText(/No active account/)).not.toBeInTheDocument();
  });
});
