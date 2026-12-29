import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import { forgotPassword } from "@/auth/api";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";

/** Mot de passe oublié : demande d'un lien de réinitialisation par email (public). */
export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await forgotPassword(email.trim());
      setSentTo(email.trim());
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="login-card">
        <h1 className="card-brand">
          <BrandLogo />
        </h1>
        <h2>Mot de passe oublié</h2>
        {sentTo ? (
          <>
            <p role="status">
              Si un compte existe pour <strong>{sentTo}</strong>, un email vient de partir avec un
              lien pour choisir un nouveau mot de passe (valable 2 heures).
            </p>
            <p className="field-help">
              Rien reçu ? Regardez dans les courriers indésirables. Un utilisateur sans email doit
              demander à son administrateur de lui définir un mot de passe.
            </p>
            <Link to="/login">Retour à la connexion</Link>
          </>
        ) : (
          <form onSubmit={onSubmit}>
            <p>
              Saisissez l'email de votre compte : nous vous enverrons un lien de réinitialisation.
            </p>
            <ErrorBanner error={error} />
            <label>
              Email
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                autoFocus
              />
            </label>
            <button type="submit" disabled={busy || !email.trim()}>
              {busy ? "Envoi…" : "Recevoir le lien"}
            </button>
            <p className="login-alt">
              <Link to="/login">Retour à la connexion</Link>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
