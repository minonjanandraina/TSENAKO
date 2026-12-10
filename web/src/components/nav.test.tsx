import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { useSession } from "@/auth/session";
import { server } from "@/test/server";

import { Layout } from "./Layout";
import { activeGroup, visibleNav } from "./nav";
import { privilegesOf } from "@/test/privileges";

const outline = (...roles: string[]) =>
  visibleNav(privilegesOf(...roles)).map(
    (g) => `${g.label}: ${g.items.map((i) => i.label).join(", ")}`,
  );

describe("menu groupé par activité (RG-X6)", () => {
  it("caissier : comptoir, clients, dépenses ; aucun groupe vide", () => {
    expect(outline("CASHIER")).toEqual([
      "Accueil: Tableau de bord, Notifications",
      "Caisse: Ventes, Retours, Sessions de caisse",
      "Clients: Clients",
      "Trésorerie: Dépenses",
      "Achats: Fournisseurs",
      "Catalogue: Produits, Catégories",
      "Paramétrage: Lieux",
    ]);
  });

  it("vendeur : seulement « Ventes » dans la caisse ; pas de Stock, Gestion ni Trésorerie", () => {
    const groups = outline("SELLER");
    expect(groups).toContain("Caisse: Ventes");
    expect(groups.some((g) => /^(Stock|Gestion|Trésorerie)/.test(g))).toBe(false);
  });

  it("rôle personnalisé : un seul privilège ouvre son lien, sans le reste du groupe", () => {
    const groups = visibleNav(["sale.pay"]).map((g) => g.label);
    expect(groups).not.toContain("Stock");
    expect(
      visibleNav(["stock.view"])
        .find((g) => g.label === "Stock")
        ?.items.map((i) => i.label),
    ).toEqual(["Stock"]);
  });

  it("propriétaire : tous les groupes, dans l'ordre d'usage", () => {
    expect(visibleNav(privilegesOf("OWNER")).map((g) => g.label)).toEqual([
      "Accueil",
      "Caisse",
      "Clients",
      "Trésorerie",
      "Stock",
      "Achats",
      "Catalogue",
      "Gestion",
      "Paramétrage",
    ]);
  });

  it("ne confond pas /sale-returns avec /sales ; une sous-page ouvre son groupe", () => {
    const groups = visibleNav(privilegesOf("OWNER"));
    expect(activeGroup("/sales/12", groups)).toBe("Caisse");
    expect(activeGroup("/expense-categories", groups)).toBe("Trésorerie");
    expect(activeGroup("/", groups)).toBe("Accueil");
    expect(activeGroup("/inconnue", groups)).toBeUndefined();
  });
});

function renderLayout(path: string) {
  useSession.getState().setTokens("a", "r");
  useSession.getState().setContext({
    user: { username: "caisse1", uuid: "u" },
    company: { id: 1, uuid: "c", name: "Boutique" },
    roles: ["CASHIER"],
    privileges: privilegesOf("CASHIER"),
    stores: [{ id: 1, uuid: "s", name: "PDV 1" }],
    storages: [],
    settings: {},
  });
  server.use(
    http.get("*/api/v1/notifications", () => HttpResponse.json({ unread: 0, results: [] })),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Layout />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return screen.getByRole("navigation", { name: "Menu principal" });
}

describe("menu en accordéon", () => {
  it("groupes réduits par défaut, sauf celui de la page courante ; un clic développe puis réduit", async () => {
    const menu = renderLayout("/");
    expect(within(menu).getByRole("button", { name: "Accueil" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const caisse = within(menu).getByRole("button", { name: "Caisse" });
    expect(caisse).toHaveAttribute("aria-expanded", "false");
    expect(within(menu).queryByRole("link", { name: "Ventes" })).toBeNull();

    await userEvent.click(caisse);
    expect(caisse).toHaveAttribute("aria-expanded", "true");
    // Accordéon exclusif : développer « Caisse » réduit « Accueil ».
    expect(within(menu).getByRole("button", { name: "Accueil" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    const list = within(menu).getByRole("group", { name: "Caisse" });
    expect(
      within(list)
        .getAllByRole("link")
        .map((l) => l.textContent),
    ).toEqual(["Ventes", "Retours", "Sessions de caisse"]);
    // Icônes blanches décoratives : 1 par lien (+ groupe et chevron dans le bouton).
    const icons = list.querySelectorAll("svg.icon");
    expect(icons).toHaveLength(3);
    icons.forEach((svg) => expect(svg).toHaveAttribute("aria-hidden", "true"));
    expect(caisse.querySelectorAll("svg.icon")).toHaveLength(2);

    await userEvent.click(caisse);
    expect(caisse).toHaveAttribute("aria-expanded", "false");
    expect(within(menu).queryByRole("link", { name: "Ventes" })).toBeNull();
  });

  it("en arrivant directement sur une page (lien, notification), son groupe est déjà ouvert", () => {
    const menu = renderLayout("/sales/42");
    expect(within(menu).getByRole("button", { name: "Caisse" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(within(menu).getByRole("link", { name: "Ventes" })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: "Accueil" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });
});
