import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import { signup, type SignupInput } from "@/auth/api";
import { ErrorBanner } from "@/components/ErrorBanner";
import { APP_NAME } from "@/lib/brand";

const EMPTY: SignupInput = {
  companyName: "",
  firstName: "",
  lastName: "",
  email: "",
  phone: "",
  website: "",
};

/**
 * Inscription gratuite d'une entreprise (public, RG-X14). Le serveur crée l'espace de la
 * société (dépôt, point de vente, caisse…) et envoie un lien d'activation : le mot de passe
 * se choisit sur `/activate`, comme pour une invitation.
 */
export function SignupPage() {
  const [form, setForm] = useState<SignupInput>(EMPTY);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<{ email: string; emailSent: boolean } | null>(null);

  const set = (key: keyof SignupInput) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));
  const complete =
    form.companyName.trim() &&
    form.firstName.trim() &&
    form.lastName.trim() &&
    form.email.trim() &&
    form.phone.trim();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await signup({
        ...form,
        companyName: form.companyName.trim(),
        firstName: form.firstName.trim(),
        lastName: form.lastName.trim(),
        email: form.email.trim(),
        phone: form.phone.trim(),
      });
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
        <h1>{APP_NAME}</h1>
        <h2>Créer un compte entreprise</h2>
        {body}
      </div>
    </div>
  );
}
