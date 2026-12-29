import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { server } from "@/test/server";

import { SignupPage } from "./SignupPage";

function setup() {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <p>Connexion</p> },
      { path: "/signup", element: <SignupPage /> },
    ],
    { initialEntries: ["/signup"] },
  );
  render(<RouterProvider router={router} />);
}

async function fill() {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Nom de l'entreprise"), "Épicerie Soa");
  await user.type(screen.getByLabelText("Prénom"), "Soa");
  await user.type(screen.getByLabelText("Nom"), "Rabe");
  await user.type(screen.getByLabelText("Email"), "soa@example.com");
  await user.type(screen.getByLabelText("Téléphone"), "0340000001");
  // Entreprise formelle : NIF, STAT, forme juridique, siège.
  await user.click(screen.getByLabelText("Entreprise formelle (avec NIF et STAT)"));
  await user.type(screen.getByLabelText("NIF"), "4001234567");
  await user.type(screen.getByLabelText("STAT"), "47111112020001234");
  await user.selectOptions(screen.getByLabelText("Forme juridique"), "SARL");
  await user.type(screen.getByLabelText("Adresse du siège"), "Analakely");
  return user;
}

describe("Inscription d'une entreprise", () => {
  it("envoie le formulaire puis demande de vérifier sa boîte mail", async () => {
    let sent: unknown = null;
    server.use(
      http.post("*/api/v1/auth/signup", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          { status: "pending", email: "soa@example.com", emailSent: true },
          { status: 201 },
        );
      }),
    );
    setup();
    const submit = screen.getByRole("button", { name: "Créer mon espace" });
    expect(submit).toBeDisabled();
    const user = await fill();
    await user.click(submit);

    expect(await screen.findByRole("status")).toHaveTextContent("soa@example.com");
    expect(sent).toEqual({
      companyName: "Épicerie Soa",
      firstName: "Soa",
      lastName: "Rabe",
      email: "soa@example.com",
      phone: "0340000001",
      website: "",
      legalStatus: "FORMAL",
      nif: "4001234567",
      stat: "47111112020001234",
      address: "Analakely",
      legalForm: "SARL",
      rcsNumber: "",
    });
    expect(screen.getByRole("link", { name: "Aller à la connexion" })).toBeInTheDocument();
  });

  it("email déjà utilisé : affiche le message du serveur, garde le formulaire", async () => {
    server.use(
      http.post("*/api/v1/auth/signup", () =>
        HttpResponse.json(
          { code: "EMAIL_TAKEN", rule: "RG-X14", message: "un compte existe déjà avec cet email" },
          { status: 409 },
        ),
      ),
    );
    setup();
    const user = await fill();
    await user.click(screen.getByRole("button", { name: "Créer mon espace" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("un compte existe déjà");
    expect(screen.getByLabelText("Nom de l'entreprise")).toHaveValue("Épicerie Soa");
  });

  it("email non parti : propose de renvoyer le formulaire", async () => {
    server.use(
      http.post("*/api/v1/auth/signup", () =>
        HttpResponse.json(
          { status: "pending", email: "soa@example.com", emailSent: false },
          { status: 201 },
        ),
      ),
    );
    setup();
    const user = await fill();
    await user.click(screen.getByRole("button", { name: "Créer mon espace" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("n'a pas pu partir");
    await user.click(screen.getByRole("button", { name: "Revenir au formulaire" }));
    expect(screen.getByLabelText("Email")).toHaveValue("soa@example.com");
  });

  it("activité informelle : demande la CIN du responsable et n'envoie ni NIF ni STAT", async () => {
    let sent: Record<string, unknown> | null = null;
    server.use(
      http.post("*/api/v1/auth/signup", async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          { status: "pending", email: "soa@example.com", emailSent: true },
          { status: 201 },
        );
      }),
    );
    setup();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nom de l'entreprise"), "Épicerie Soa");
    await user.type(screen.getByLabelText("Prénom"), "Soa");
    await user.type(screen.getByLabelText("Nom"), "Rabe");
    await user.type(screen.getByLabelText("Email"), "soa@example.com");
    await user.type(screen.getByLabelText("Téléphone"), "0340000001");
    const submit = screen.getByRole("button", { name: "Créer mon espace" });
    expect(submit).toBeDisabled(); // statut pas encore choisi

    await user.click(screen.getByLabelText("Activité informelle (sans NIF ni STAT)"));
    expect(screen.queryByLabelText("NIF")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Numéro CIN"), "101211123456");
    await user.type(screen.getByLabelText("Date de délivrance CIN"), "2015-03-10");
    await user.type(screen.getByLabelText("Date de naissance"), "1990-05-02");
    await user.type(screen.getByLabelText("Lieu de naissance"), "Antsirabe");
    expect(submit).toBeDisabled(); // adresse de l'activité manquante
    await user.type(screen.getByLabelText("Adresse de l'activité"), "Marché Analakely");
    await user.click(submit);

    expect(await screen.findByRole("status")).toHaveTextContent("soa@example.com");
    expect(sent).toMatchObject({
      legalStatus: "INFORMAL",
      cinNumber: "101211123456",
      cinIssueDate: "2015-03-10",
      birthDate: "1990-05-02",
      birthPlace: "Antsirabe",
      activityAddress: "Marché Analakely",
    });
    expect(sent).not.toHaveProperty("nif");
  });
});
