import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { login } from "@/auth/api";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";
import { APP_TAGLINE } from "@/lib/brand";
import { ApiError } from "@/lib/errors";

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  // Page demandée avant la redirection (session expirée) ; jamais une URL externe.
  const from = (location.state as { from?: string } | null)?.from;
  const target = from && from.startsWith("/") && !from.startsWith("//") ? from : "/";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
      navigate(target, { replace: true });
    } catch (err) {
      // Le 401 de /auth/token (message DRF en anglais) = identifiants refusés.
      setError(
        err instanceof ApiError && err.status === 401
          ? new Error("Identifiant ou mot de passe incorrect (ou compte désactivé).")
          : err,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login login-split">
      <section className="login-intro" aria-labelledby="login-intro-title">
        <h1 id="login-intro-title" className="login-brand">
          <BrandLogo className="login-logo" />
        </h1>
        <p className="login-tagline">{APP_TAGLINE}</p>
        <p>
          Ventes, stock, achats, caisse et comptabilité réunis au même endroit. Pensé pour les
          boutiques, épiceries et grossistes de Madagascar — et entièrement gratuit.
        </p>
        <ul className="login-features">
          <li>
            <strong>Ventes et caisse</strong> : encaissement, crédits clients, clôture de caisse
            sans écart.
          </li>
          <li>
            <strong>Stock en temps réel</strong> dans chaque dépôt et point de vente, inventaires et
            transferts.
          </li>
          <li>
            <strong>Achats fournisseurs</strong> et coût moyen calculé automatiquement pour
            connaître votre vraie marge.
          </li>
          <li>
            <strong>Comptabilité PCG 2005</strong> tenue automatiquement à chaque opération.
          </li>
        </ul>
      </section>
      <form onSubmit={onSubmit} className="login-card">
        <h2>Connexion</h2>
        <ErrorBanner error={error} />
        <label>
          {t("login.username")}
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
        </label>
        <label>
          {t("login.password")}
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <Link to="/forgot-password" className="login-forgot">
          Mot de passe oublié ?
        </Link>
        <button type="submit" disabled={busy || !username || !password}>
          {busy ? t("login.loading") : t("login.submit")}
        </button>
        <p className="login-alt">
          Nouveau ? <Link to="/signup">Créer un compte entreprise (gratuit)</Link>
        </p>
      </form>
    </div>
  );
}
