import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { type AuthContext, useSession } from "@/auth/session";
import { Toaster } from "@/components/Toast";
import { server } from "@/test/server";

import type { AppUser, Role } from "@/lib/admin";
import { privilegesOf } from "@/test/privileges";

import { AdminPage } from "./AdminPage";

const OWNER: AuthContext = {
  user: { username: "owner", uuid: "u-1" },
  company: { id: 1, uuid: "c-1", name: "Boutique Démo" },
  roles: ["OWNER"],
  privileges: privilegesOf("OWNER"),
  stores: [
    { id: 1, uuid: "s-1", name: "PDV 1" },
    { id: 2, uuid: "s-2", name: "PDV 2" },
  ],
  storages: [{ id: 1, uuid: "d-1", name: "Dépôt" }],
  settings: {},
};

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AdminPage />
        <Toaster />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const role = (id: number, code: string, name: string, extra: Partial<Role> = {}): Role => ({
  id,
  uuid: `r-${id}`,
  code,
  name,
  description: "",
  isSystem: false,
  privileges: privilegesOf(code),
  userCount: 1,
  ...extra,
});

const ROLES: Role[] = [
  role(1, "OWNER", "Propriétaire", { isSystem: true }),
  role(2, "MANAGER", "Gérant"),
  role(3, "CASHIER", "Caissier"),
  role(4, "SELLER", "Vendeur"),
];

const user = (id: number, username: string, roleCodes: string[], extra: Partial<AppUser> = {}) => ({
  id,
  username,
  email: username.includes("@") ? username : "",
  firstName: "",
  lastName: "",
  fullName: "",
  phone: "",
  jobTitle: "",
  note: "",
  uuid: `u-${id}`,
  isActive: true,
  status: "ACTIVE" as AppUser["status"],
  mustChangePassword: false,
  roles: roleCodes,
  roleIds: ROLES.filter((r) => roleCodes.includes(r.code)).map((r) => r.id),
  allPlaces: roleCodes.includes("OWNER") || roleCodes.includes("MANAGER"),
  storeIds: [] as number[],
  storageIds: [] as number[],
  ...extra,
});

beforeEach(() => {
  useSession.getState().setTokens("access-123", "refresh-123");
  useSession.getState().setContext(OWNER);
});

describe("AdminPage — utilisateurs (§13.3, RG-X2)", () => {
  it("invite par email, renvoie l'invitation, retire un rôle et désactive après confirmation", async () => {
    let users = [user(1, "owner", ["OWNER"]), user(2, "vendeur1", ["SELLER"])];
    let created: Record<string, unknown> | undefined;
    let removed: string | undefined;
    let patched: Record<string, unknown> | undefined;
    let resent = 0;
    server.use(
      http.get("*/api/v1/users", () => HttpResponse.json({ users })),
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: ROLES })),
      http.post("*/api/v1/users", async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        const u = user(3, "caisse1@example.com", ["CASHIER"], { status: "PENDING" });
        users = [...users, u];
        return HttpResponse.json({ ...u, inviteSent: true }, { status: 201 });
      }),
      http.post("*/api/v1/users/3/invite", () => {
        resent += 1;
        return HttpResponse.json({ ...users[2], inviteSent: true });
      }),
      http.delete("*/api/v1/users/:id/roles/:roleId", ({ params }) => {
        removed = `${params.id}/${params.roleId}`;
        users = users.map((u) => (u.id === 2 ? { ...u, roles: [], roleIds: [] } : u));
        return HttpResponse.json(users[1]);
      }),
      http.patch("*/api/v1/users/:id", async ({ request }) => {
        patched = (await request.json()) as Record<string, unknown>;
        users = users.map((u) =>
          u.id === 2 ? { ...u, isActive: false, status: "DISABLED" as const } : u,
        );
        return HttpResponse.json(users[1]);
      }),
    );
    renderAt("/admin?tab=users");

    expect(await screen.findByText("vendeur1")).toBeInTheDocument();
    // On ne peut pas se retirer soi-même le rôle propriétaire, ni se désactiver.
    expect(
      screen.queryByRole("button", { name: /Retirer le rôle Propriétaire à owner/ }),
    ).toBeNull();
    expect(screen.getAllByRole("button", { name: "Désactiver" })).toHaveLength(1);

    // Invitation : refus côté client sans rôle, puis envoi (fiche + email + ids de rôle).
    await userEvent.click(screen.getByRole("button", { name: "Nouvel utilisateur" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Prénom/), "Rasoa");
    await userEvent.type(within(dialog).getByLabelText(/^Nom/), "Rakoto");
    await userEvent.type(within(dialog).getByLabelText(/Adresse email/), "caisse1@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: "Envoyer l'invitation" }));
    expect(await within(dialog).findByText("Choisissez au moins un rôle.")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByLabelText("Caissier"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Envoyer l'invitation" }));
    expect(
      await screen.findByText("Invitation envoyée à caisse1@example.com."),
    ).toBeInTheDocument();
    expect(created).toEqual({
      email: "caisse1@example.com",
      roleIds: [3],
      firstName: "Rasoa",
      lastName: "Rakoto",
      phone: "",
      jobTitle: "",
      note: "",
    });

    // Compte en attente : statut et renvoi de l'invitation.
    const pending = (await screen.findByText("caisse1@example.com")).closest("tr") as HTMLElement;
    expect(within(pending).getByText("Invitation envoyée")).toBeInTheDocument();
    await userEvent.click(within(pending).getByRole("button", { name: "Renvoyer l'invitation" }));
    expect(
      await screen.findByText("Invitation renvoyée à caisse1@example.com."),
    ).toBeInTheDocument();
    expect(resent).toBe(1);

    // Retrait de rôle : DELETE /users/2/roles/4 (id du rôle Vendeur).
    await userEvent.click(
      screen.getByRole("button", { name: "Retirer le rôle Vendeur à vendeur1" }),
    );
    expect(await screen.findByText("Rôle retiré.")).toBeInTheDocument();
    expect(removed).toBe("2/4");

    // Désactivation avec confirmation.
    const row = screen.getByText("vendeur1").closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Désactiver" }));
    const confirm = await screen.findByRole("dialog", { name: "Désactiver vendeur1" });
    await userEvent.click(within(confirm).getByRole("button", { name: "Désactiver" }));
    expect(await screen.findByText("Utilisateur désactivé.")).toBeInTheDocument();
    expect(patched).toEqual({ isActive: false });
    expect(await within(row).findByRole("button", { name: "Réactiver" })).toBeInTheDocument();
  });

  it("affiche le message précis du serveur (dernier propriétaire, 422)", async () => {
    server.use(
      http.get("*/api/v1/users", () =>
        HttpResponse.json({ users: [user(1, "owner", ["OWNER"]), user(2, "boss2", ["OWNER"])] }),
      ),
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: ROLES })),
      http.delete("*/api/v1/users/2/roles/1", () =>
        HttpResponse.json(
          {
            code: "LAST_OWNER",
            rule: "RG-X6",
            message: "la société doit garder au moins un propriétaire actif",
          },
          { status: 422 },
        ),
      ),
    );
    renderAt("/admin?tab=users");
    await userEvent.click(
      await screen.findByRole("button", { name: "Retirer le rôle Propriétaire à boss2" }),
    );
    expect(
      await screen.findByText("la société doit garder au moins un propriétaire actif"),
    ).toBeInTheDocument();
  });
});

describe("AdminPage — lieux des utilisateurs (RG-X6)", () => {
  it("signale un compte sans lieu, puis affecte un point de vente et un dépôt", async () => {
    let users = [user(1, "owner", ["OWNER"]), user(2, "caisse1", ["CASHIER"])];
    let sent: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/users", () => HttpResponse.json({ users })),
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: ROLES })),
      http.put("*/api/v1/users/2/places", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        users = users.map((u) => (u.id === 2 ? { ...u, ...(sent as object) } : u));
        return HttpResponse.json(users[1]);
      }),
    );
    renderAt("/admin?tab=users");

    const row = (await screen.findByText("caisse1")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Aucun lieu")).toBeInTheDocument();
    const ownerRow = screen.getByText("owner").closest("tr") as HTMLElement;
    expect(within(ownerRow).getByText("Toute la société")).toBeInTheDocument();

    await userEvent.click(within(row).getByRole("button", { name: "Lieux" }));
    const dialog = await screen.findByRole("dialog", { name: "Lieux de caisse1" });
    await userEvent.click(within(dialog).getByLabelText("PDV 2"));
    await userEvent.click(within(dialog).getByLabelText("Dépôt"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Lieux enregistrés.")).toBeInTheDocument();
    expect(sent).toEqual({ storeIds: [2], storageIds: [1] });
    expect(await within(row).findByText("PDV 2, Dépôt")).toBeInTheDocument();
  });
});

describe("AdminPage — rôles & droits (RG-X6)", () => {
  const CATALOG = [
    { code: "sale.create", module: "Ventes", label: "Créer et modifier une vente" },
    { code: "sale.pay", module: "Ventes", label: "Encaisser une vente" },
    {
      code: "cash_session.manage",
      module: "Caisse",
      label: "Ouvrir et clôturer une session de caisse",
    },
    {
      code: "user.manage",
      module: "Administration",
      label: "Gérer utilisateurs, rôles et affectations",
    },
  ];

  it("crée un rôle en cochant ses droits ; le rôle propriétaire est verrouillé", async () => {
    let roles = [...ROLES];
    let created: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: roles })),
      http.get("*/api/v1/privileges", () => HttpResponse.json({ privileges: CATALOG })),
      http.post("*/api/v1/roles", async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        const r = role(9, "CAISSE_SOIR", "Caisse soir", {
          privileges: created.privileges as string[],
          userCount: 0,
        });
        roles = [...roles, r];
        return HttpResponse.json(r, { status: 201 });
      }),
    );
    renderAt("/admin?tab=roles");

    const ownerRow = (await screen.findByText("Propriétaire")).closest("tr") as HTMLElement;
    expect(within(ownerRow).getByText("Verrouillé")).toBeInTheDocument();
    expect(within(ownerRow).getByText("Tous")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Nouveau rôle" }));
    const dialog = await screen.findByRole("dialog", { name: "Nouveau rôle" });
    await userEvent.type(within(dialog).getByLabelText(/Nom/), "Caisse soir");
    await userEvent.click(await within(dialog).findByLabelText("Tout le module Ventes"));
    await userEvent.click(
      within(dialog).getByLabelText("Ouvrir et clôturer une session de caisse"),
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer le rôle" }));

    expect(await screen.findByText("Rôle créé.")).toBeInTheDocument();
    expect(created).toEqual({
      name: "Caisse soir",
      description: "",
      privileges: ["sale.create", "sale.pay", "cash_session.manage"],
    });
    const row = (await screen.findByText("Caisse soir")).closest("tr") as HTMLElement;
    expect(within(row).getByText("3 action(s)")).toBeInTheDocument();
  });

  it("un gérant ne peut pas accorder un droit qu'il n'a pas", async () => {
    useSession
      .getState()
      .setContext({ ...OWNER, roles: ["MANAGER"], privileges: ["user.manage", "sale.create"] });
    server.use(
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: ROLES })),
      http.get("*/api/v1/privileges", () => HttpResponse.json({ privileges: CATALOG })),
    );
    renderAt("/admin?tab=roles");
    await userEvent.click(await screen.findByRole("button", { name: "Nouveau rôle" }));
    const dialog = await screen.findByRole("dialog", { name: "Nouveau rôle" });
    expect(await within(dialog).findByLabelText("Créer et modifier une vente")).toBeEnabled();
    expect(within(dialog).getByLabelText("Encaisser une vente")).toBeDisabled();
  });
});

describe("AdminPage — paramètres (RG-X11)", () => {
  it("refuse une remise hors bornes côté client, enregistre puis recharge le contexte", async () => {
    let saved: { key: string; value: unknown } | undefined;
    let meCalls = 0;
    server.use(
      http.get("*/api/v1/settings", () =>
        HttpResponse.json({ DISCOUNT_MAX_PERCENT: "10", CUSTOM_FLAG: "x" }),
      ),
      http.put("*/api/v1/settings/:key", async ({ params, request }) => {
        const body = (await request.json()) as { value: unknown };
        saved = { key: String(params.key), value: body.value };
        return HttpResponse.json({ key: params.key, value: body.value });
      }),
      http.get("*/api/v1/auth/me", () => {
        meCalls += 1;
        return HttpResponse.json({ ...OWNER, settings: { DISCOUNT_MAX_PERCENT: "15" } });
      }),
    );
    renderAt("/admin?tab=settings");

    const input = await screen.findByLabelText("Remise maximale sans validation (%)");
    // Les paramètres inconnus du web restent éditables (texte libre).
    expect(screen.getByLabelText("CUSTOM_FLAG")).toHaveValue("x");
    // Valeur par défaut signalée pour une clé jamais enregistrée.
    expect(screen.getAllByText("Valeur par défaut (non encore enregistrée).").length).toBe(3);

    const row = input.closest("form") as HTMLElement;
    await userEvent.clear(input);
    await userEvent.type(input, "150");
    await userEvent.click(within(row).getByRole("button", { name: "Enregistrer" }));
    expect(await within(row).findByText("Entre 0 et 100.")).toBeInTheDocument();
    expect(saved).toBeUndefined();

    await userEvent.clear(input);
    await userEvent.type(input, "15");
    await userEvent.click(within(row).getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Paramètre enregistré.")).toBeInTheDocument();
    expect(saved).toEqual({ key: "DISCOUNT_MAX_PERCENT", value: "15" });
    await expect.poll(() => meCalls).toBe(1);
    await expect
      .poll(() => useSession.getState().context?.settings.DISCOUNT_MAX_PERCENT)
      .toBe("15");
  });
});

describe("AdminPage — appareils (RG-X8)", () => {
  const DEVICE = {
    id: 7,
    deviceId: "tel-pdv1",
    storeId: 1,
    storeName: "PDV 1",
    isActive: true,
    lastSyncAt: "2026-12-08T07:30:00Z",
    createdAt: "2026-12-01T07:30:00Z",
  };

  it("enregistre un appareil sur un PDV libre, affiche la clé une fois, puis révoque", async () => {
    let devices = [DEVICE];
    let registered: Record<string, unknown> | undefined;
    let revoked = false;
    server.use(
      http.get("*/api/v1/devices", () => HttpResponse.json({ devices })),
      http.get("*/api/v1/sync/status", () =>
        HttpResponse.json({
          devices: [
            {
              deviceId: "tel-pdv1",
              storeId: 1,
              isActive: true,
              lastSyncAt: DEVICE.lastSyncAt,
              lastRun: { direction: "PUSH", table: "sale", status: "PARTIAL" },
            },
          ],
        }),
      ),
      http.post("*/api/v1/devices", async ({ request }) => {
        registered = (await request.json()) as Record<string, unknown>;
        const d = { ...DEVICE, id: 8, deviceId: "tel-pdv2", storeId: 2, storeName: "PDV 2" };
        devices = [...devices, d];
        return HttpResponse.json({ ...d, key: "cle-secrete-123" }, { status: 201 });
      }),
      http.post("*/api/v1/devices/7/revoke", () => {
        revoked = true;
        devices = devices.map((d) => (d.id === 7 ? { ...d, isActive: false } : d));
        return HttpResponse.json(devices[0]);
      }),
    );
    renderAt("/admin?tab=devices");

    expect(await screen.findByText("tel-pdv1")).toBeInTheDocument();
    expect(await screen.findByText(/Envoi · sale · partiel/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Enregistrer un appareil" }));
    const dialog = await screen.findByRole("dialog");
    // PDV 1 a déjà un appareil actif : seul PDV 2 est proposé (RG-X8).
    const store = within(dialog).getByLabelText("Point de vente");
    expect(
      within(store)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["PDV 2"]);
    await userEvent.type(within(dialog).getByLabelText(/Identifiant de l'appareil/), "tel-pdv2");
    await userEvent.click(within(dialog).getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByLabelText("Clé de l'appareil")).toHaveTextContent("cle-secrete-123");
    expect(registered).toEqual({ deviceId: "tel-pdv2", storeId: 2 });
    await userEvent.click(screen.getByRole("button", { name: "Terminé" }));
    expect(screen.queryByText("cle-secrete-123")).not.toBeInTheDocument();

    const row = (await screen.findByText("tel-pdv1")).closest("tr") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Révoquer" }));
    const confirm = await screen.findByRole("dialog", { name: "Révoquer tel-pdv1" });
    await userEvent.click(within(confirm).getByRole("button", { name: "Révoquer" }));
    expect(await screen.findByText(/Appareil révoqué/)).toBeInTheDocument();
    expect(revoked).toBe(true);
    expect(await within(row).findByText("Révoqué")).toBeInTheDocument();
  });

  it("le gérant ne voit que l'onglet appareils, en lecture seule", async () => {
    useSession
      .getState()
      .setContext({ ...OWNER, roles: ["MANAGER"], privileges: privilegesOf("MANAGER") });
    server.use(
      http.get("*/api/v1/devices", () => HttpResponse.json({ devices: [DEVICE] })),
      http.get("*/api/v1/sync/status", () => HttpResponse.json({ devices: [] })),
    );
    renderAt("/admin?tab=users"); // onglet interdit demandé dans l'URL → repli sur « appareils »
    expect(await screen.findByText("tel-pdv1")).toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Appareils & synchro"]);
    expect(screen.queryByRole("button", { name: "Enregistrer un appareil" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Révoquer" })).toBeNull();
  });
});

describe("AdminPage — société", () => {
  it("enregistre la société et recharge le contexte (nom affiché en haut)", async () => {
    let put: Record<string, unknown> | undefined;
    const company = {
      id: 1,
      uuid: "c-1",
      name: "Boutique Démo",
      code: "C1",
      description: null,
      address: "Tana",
      nif: "N",
      stat: "S",
    };
    server.use(
      http.get("*/api/v1/company", () => HttpResponse.json(company)),
      http.put("*/api/v1/company", async ({ request }) => {
        put = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...company, ...put });
      }),
      http.get("*/api/v1/auth/me", () =>
        HttpResponse.json({ ...OWNER, company: { ...OWNER.company, name: "Épicerie Rova" } }),
      ),
    );
    renderAt("/admin");
    const name = await screen.findByLabelText(/Raison sociale/);
    await userEvent.clear(name);
    await userEvent.type(name, "Épicerie Rova");
    await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Société enregistrée.")).toBeInTheDocument();
    expect(put).toMatchObject({ name: "Épicerie Rova", address: "Tana", nif: "N", stat: "S" });
    await expect.poll(() => useSession.getState().context?.company.name).toBe("Épicerie Rova");
  });
});

describe("AdminPage — fiche utilisateur", () => {
  it("crée avec un mot de passe provisoire (sans email) puis modifie la fiche", async () => {
    let users = [user(1, "owner", ["OWNER"])];
    let created: Record<string, unknown> | undefined;
    let patched: Record<string, unknown> | undefined;
    server.use(
      http.get("*/api/v1/users", () => HttpResponse.json({ users })),
      http.get("*/api/v1/roles", () => HttpResponse.json({ results: ROLES })),
      http.post("*/api/v1/users", async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        const u = user(5, "hery@example.com", ["SELLER"], {
          firstName: "Hery",
          lastName: "Andria",
          fullName: "Hery Andria",
          phone: "034 00 000 00",
          jobTitle: "Vendeur",
          mustChangePassword: true,
        });
        users = [...users, u];
        return HttpResponse.json({ ...u, inviteSent: false }, { status: 201 });
      }),
      http.patch("*/api/v1/users/5", async ({ request }) => {
        patched = (await request.json()) as Record<string, unknown>;
        users = users.map((u) => (u.id === 5 ? { ...u, ...patched, fullName: "Hery Andria" } : u));
        return HttpResponse.json(users[1]);
      }),
    );
    renderAt("/admin?tab=users");
    await screen.findByText("owner");

    await userEvent.click(screen.getByRole("button", { name: "Nouvel utilisateur" }));
    const dialog = await screen.findByRole("dialog");
    // Sections de la fiche.
    for (const title of ["Identité", "Contact et connexion", "Accès", "Note interne"])
      expect(within(dialog).getByRole("group", { name: title })).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText(/Prénom/), "Hery");
    await userEvent.type(within(dialog).getByLabelText(/^Nom/), "Andria");
    await userEvent.type(within(dialog).getByLabelText(/Adresse email/), "hery@example.com");
    await userEvent.type(within(dialog).getByLabelText("Téléphone"), "034 00 000 00");
    await userEvent.type(within(dialog).getByLabelText(/Fonction/), "Vendeur");
    await userEvent.click(within(dialog).getByLabelText("Vendeur"));
    await userEvent.click(within(dialog).getByLabelText("Définir un mot de passe provisoire"));
    await userEvent.type(within(dialog).getByLabelText(/Mot de passe provisoire/), "court");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer l'utilisateur" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Mot de passe provisoire : 8 caractères minimum.",
    );
    await userEvent.type(within(dialog).getByLabelText(/Mot de passe provisoire/), "-ok-123");
    await userEvent.click(within(dialog).getByRole("button", { name: "Créer l'utilisateur" }));
    expect(
      (await screen.findAllByText(/Donnez-lui son mot de passe provisoire/)).length,
    ).toBeGreaterThan(0);
    expect(created).toMatchObject({
      email: "hery@example.com",
      firstName: "Hery",
      lastName: "Andria",
      phone: "034 00 000 00",
      jobTitle: "Vendeur",
      roleIds: [4],
      password: "court-ok-123",
    });

    // La liste montre nom, téléphone et fonction ; « Modifier » ouvre la fiche pré-remplie.
    const row = (await screen.findByText("Hery Andria")).closest("tr") as HTMLElement;
    expect(within(row).getByText("034 00 000 00")).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Modifier" }));
    const edit = await screen.findByRole("dialog", { name: /Modifier Hery Andria/ });
    expect(within(edit).queryByRole("group", { name: "Accès" })).toBeNull();
    const phone = within(edit).getByLabelText("Téléphone");
    expect(phone).toHaveValue("034 00 000 00");
    await userEvent.clear(phone);
    await userEvent.type(phone, "032 11 111 11");
    await userEvent.click(within(edit).getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Fiche utilisateur enregistrée.")).toBeInTheDocument();
    // Email inchangé : non envoyé.
    expect(patched).toEqual({
      firstName: "Hery",
      lastName: "Andria",
      phone: "032 11 111 11",
      jobTitle: "Vendeur",
      note: "",
    });

    // Mise à jour manuelle du mot de passe : saisie masquée par défaut, affichable.
    const row2 = (await screen.findByText("Hery Andria")).closest("tr") as HTMLElement;
    await userEvent.click(within(row2).getByRole("button", { name: "Modifier le mot de passe" }));
    const pwd = await screen.findByRole("dialog", {
      name: /Modifier le mot de passe de Hery Andria/,
    });
    const input = within(pwd).getByLabelText(/^Mot de passe provisoire/);
    expect(input).toHaveAttribute("type", "password");
    await userEvent.click(within(pwd).getByLabelText("Afficher le mot de passe"));
    expect(input).toHaveAttribute("type", "text");
    await userEvent.type(input, "nouveau-123");
    await userEvent.click(within(pwd).getByRole("button", { name: "Enregistrer" }));
    expect(
      await screen.findByText(/devra le changer à sa prochaine connexion/),
    ).toBeInTheDocument();
    expect(patched).toEqual({ password: "nouveau-123" });
  });
});
