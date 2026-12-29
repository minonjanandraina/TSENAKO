import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { checkPasswordReset, resetPassword } from "@/auth/api";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";

const MIN_PASSWORD = 8;

/** Lien « mot de passe oublié » reçu par email (`/reset-password?uid=&token=`, public). */
export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const link = useQuery({
    queryKey: ["password-reset", uid, token],
    queryFn: () => checkPasswordReset(uid, token),
    enabled: Boolean(uid && token),
    retry: false,
  });
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (password.length < MIN_PASSWORD) {
      setError(new Error(`Mot de passe : ${MIN_PASSWORD} caractères minimum.`));
      return;
    }
    if (password !== confirm) {
      setError(new Error("Les deux mots de passe ne correspondent pas."));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await resetPassword(uid, token, password);
      setDone(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  let body;
  if (!uid || !token || link.error) {
    body = (
      <>
        <p role="alert" className="error-banner">
          Ce lien de réinitialisation est invalide, déjà utilisé ou expiré.
        </p>
        <Link to="/forgot-password">Demander un nouveau lien</Link>
      </>
    );
  } else if (!link.data) {
    body = <p>Vérification du lien…</p>;
  } else if (done) {
    body = (
      <>
        <p role="status">Votre mot de passe est changé. Connectez-vous avec :</p>
        <p>
          <strong>{link.data.username}</strong>
        </p>
        <Link to="/login">Se connecter</Link>
      </>
    );
  } else {
    body = (
      <form onSubmit={onSubmit}>
        <p>
          Choisissez un nouveau mot de passe pour{" "}
          <strong>{link.data.email || link.data.username}</strong>.
        </p>
        <ErrorBanner error={error} />
        <label>
          Nouveau mot de passe
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            autoFocus
          />
        </label>
        <label>
          Confirmer le mot de passe
          <input
            type="password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            autoComplete="new-password"
          />
        </label>
        <p className="field-help">{MIN_PASSWORD} caractères minimum.</p>
        <button type="submit" disabled={busy || !password || !confirm}>
          {busy ? "Enregistrement…" : "Changer mon mot de passe"}
        </button>
      </form>
    );
  }

  return (
    <div className="login">
      <div className="login-card">
        <h1 className="card-brand">
          <BrandLogo />
        </h1>
        <h2>Nouveau mot de passe</h2>
        {body}
      </div>
    </div>
  );
}
