import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import { LEGAL_FORMS, signup, type SignupInput } from "@/auth/api";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";

type LegalStatus = "FORMAL" | "INFORMAL";

interface Draft {
  companyName: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  website: string;
  // Entreprise formelle
  nif: string;
  stat: string;
  address: string;
  legalForm: string;
  rcsNumber: string;
  // Activité informelle
  cinNumber: string;
  cinIssueDate: string;
  birthDate: string;
  birthPlace: string;
  activityAddress: string;
}

const EMPTY: Draft = {
  companyName: "",
  firstName: "",
  lastName: "",
  email: "",
  phone: "",
  website: "",
  nif: "",
  stat: "",
  address: "",
  legalForm: "",
  rcsNumber: "",
  cinNumber: "",
  cinIssueDate: "",
  birthDate: "",
  birthPlace: "",
  activityAddress: "",
};

const COMMON = ["companyName", "firstName", "lastName", "email", "phone"] as const;
const REQUIRED: Record<LegalStatus, readonly (keyof Draft)[]> = {
  FORMAL: ["nif", "stat", "address", "legalForm"],
  INFORMAL: ["cinNumber", "cinIssueDate", "birthDate", "birthPlace", "activityAddress"],
};

/** Corps envoyé au serveur : champs communs + ceux du statut choisi seulement. */
function toInput(d: Draft, status: LegalStatus): SignupInput {
  const t = (v: string) => v.trim();
  const common = {
    companyName: t(d.companyName),
    firstName: t(d.firstName),
    lastName: t(d.lastName),
    email: t(d.email),
    phone: t(d.phone),
    website: d.website,
  };
  return status === "FORMAL"
    ? {
        ...common,
        legalStatus: "FORMAL",
        nif: t(d.nif),
        stat: t(d.stat),
        address: t(d.address),
        legalForm: d.legalForm,
        rcsNumber: t(d.rcsNumber),
      }
    : {
        ...common,
        legalStatus: "INFORMAL",
        cinNumber: t(d.cinNumber),
        cinIssueDate: d.cinIssueDate,
        birthDate: d.birthDate,
        birthPlace: t(d.birthPlace),
        activityAddress: t(d.activityAddress),
      };
}

/**
 * Inscription gratuite d'une entreprise (public, RG-X14). Le serveur crée l'espace de la
 * société (dépôt, point de vente, caisse…) et envoie un lien d'activation : le mot de passe
 * se choisit sur `/activate`, comme pour une invitation. Identification légale selon le
 * statut (RG-X16) : NIF/STAT pour une entreprise formelle, CIN du responsable sinon.
 */
export function SignupPage() {
  const [form, setForm] = useState<Draft>(EMPTY);
  const [status, setStatus] = useState<LegalStatus | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<{ email: string; emailSent: boolean } | null>(null);

  const set = (key: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));
  const complete =
    status !== null && [...COMMON, ...REQUIRED[status]].every((key) => form[key].trim() !== "");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!status) return;
    setBusy(true);
    setError(null);
    try {
      const res = await signup(toInput(form, status));
      setSent({ email: res.email, emailSent: res.emailSent });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  let body;
  if (sent) {
    body = sent.emailSent ? (
      <>
        <p role="status">
          Votre espace est prêt. Un email vient d'être envoyé à <strong>{sent.email}</strong> :
          ouvrez le lien qu'il contient pour choisir votre mot de passe et activer votre compte.
        </p>
        <p className="field-help">
          Rien reçu après quelques minutes ? Regardez dans les courriers indésirables, ou renvoyez
          le formulaire avec le même email pour recevoir un nouveau lien.
        </p>
        <Link to="/login">Aller à la connexion</Link>
      </>
    ) : (
      <>
        <p role="alert" className="error-banner">
          Votre espace est créé, mais l'email d'activation n'a pas pu partir. Réessayez dans un
          moment en renvoyant le formulaire avec le même email.
        </p>
        <button type="button" onClick={() => setSent(null)}>
          Revenir au formulaire
        </button>
      </>
    );
  } else {
    body = (
      <form onSubmit={onSubmit}>
        <p>Gratuit, sans engagement. Vous recevrez un lien par email pour activer votre compte.</p>
        <ErrorBanner error={error} />

        <h3 className="signup-section">Entreprise et responsable</h3>
        <label>
          Nom de l'entreprise
          <input
            value={form.companyName}
            onChange={set("companyName")}
            maxLength={100}
            autoComplete="organization"
            autoFocus
          />
        </label>
        <div className="signup-row">
          <label>
            Prénom
            <input
              value={form.firstName}
              onChange={set("firstName")}
              maxLength={150}
              autoComplete="given-name"
            />
          </label>
          <label>
            Nom
            <input
              value={form.lastName}
              onChange={set("lastName")}
              maxLength={150}
              autoComplete="family-name"
            />
          </label>
        </div>
        <div className="signup-row">
          <label>
            Email
            <input
              type="email"
              value={form.email}
              onChange={set("email")}
              maxLength={254}
              autoComplete="email"
            />
          </label>
          <label>
            Téléphone
            <input
              type="tel"
              value={form.phone}
              onChange={set("phone")}
              maxLength={30}
              autoComplete="tel"
              placeholder="+261 34 00 000 00"
            />
          </label>
        </div>

        <fieldset className="signup-status">
          <legend>Statut de l'entreprise</legend>
          <label className="radio">
            <input
              type="radio"
              name="legalStatus"
              checked={status === "FORMAL"}
              onChange={() => setStatus("FORMAL")}
            />
            Entreprise formelle (avec NIF et STAT)
          </label>
          <label className="radio">
            <input
              type="radio"
              name="legalStatus"
              checked={status === "INFORMAL"}
              onChange={() => setStatus("INFORMAL")}
            />
            Activité informelle (sans NIF ni STAT)
          </label>
        </fieldset>

        {status === "FORMAL" && (
          <>
            <h3 className="signup-section">Identification de l'entreprise</h3>
            <div className="signup-row">
              <label>
                NIF
                <input
                  value={form.nif}
                  onChange={set("nif")}
                  inputMode="numeric"
                  maxLength={20}
                  placeholder="10 chiffres"
                />
              </label>
              <label>
                STAT
                <input
                  value={form.stat}
                  onChange={set("stat")}
                  inputMode="numeric"
                  maxLength={30}
                  placeholder="17 chiffres"
                />
              </label>
            </div>
            <div className="signup-row">
              <label>
                Forme juridique
                <select value={form.legalForm} onChange={set("legalForm")}>
                  <option value="">— Choisir —</option>
                  {LEGAL_FORMS.map((f) => (
                    <option key={f.value} value={f.value}>
                      {f.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                N° RCS (facultatif)
                <input value={form.rcsNumber} onChange={set("rcsNumber")} maxLength={50} />
              </label>
            </div>
            <label>
              Adresse du siège
              <input
                value={form.address}
                onChange={set("address")}
                maxLength={100}
                autoComplete="street-address"
              />
            </label>
          </>
        )}

        {status === "INFORMAL" && (
          <>
            <h3 className="signup-section">Identité du responsable (CIN)</h3>
            <div className="signup-row">
              <label>
                Numéro CIN
                <input
                  value={form.cinNumber}
                  onChange={set("cinNumber")}
                  inputMode="numeric"
                  maxLength={20}
                  placeholder="12 chiffres"
                />
              </label>
              <label>
                Date de délivrance CIN
                <input type="date" value={form.cinIssueDate} onChange={set("cinIssueDate")} />
              </label>
            </div>
            <div className="signup-row">
              <label>
                Date de naissance
                <input
                  type="date"
                  value={form.birthDate}
                  onChange={set("birthDate")}
                  autoComplete="bday"
                />
              </label>
              <label>
                Lieu de naissance
                <input value={form.birthPlace} onChange={set("birthPlace")} maxLength={100} />
              </label>
            </div>
            <label>
              Adresse de l'activité
              <input
                value={form.activityAddress}
                onChange={set("activityAddress")}
                maxLength={100}
                autoComplete="street-address"
              />
            </label>
          </>
        )}

        {/* Champ piège : invisible pour un humain, rempli par les robots. */}
        <div className="hp-field" aria-hidden="true">
          <label>
            Site web
            <input
              value={form.website}
              onChange={set("website")}
              tabIndex={-1}
              autoComplete="off"
            />
          </label>
        </div>
        <button type="submit" disabled={busy || !complete}>
          {busy ? "Création…" : "Créer mon espace"}
        </button>
        <p className="login-alt">
          Déjà inscrit ? <Link to="/login">Se connecter</Link>
        </p>
      </form>
    );
  }

  return (
    <div className="login">
      <div className="login-card signup-card">
        <h1 className="card-brand">
          <BrandLogo />
        </h1>
        <h2>Créer un compte entreprise</h2>
        {body}
      </div>
    </div>
  );
}
