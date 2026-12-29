import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { activate, checkActivation } from "@/auth/api";
import { BrandLogo } from "@/components/BrandLogo";
import { ErrorBanner } from "@/components/ErrorBanner";

const MIN_PASSWORD = 8;

/** Activation d'un compte invité par email (lien `/activate?uid=&token=`, public, usage unique). */
export function ActivatePage() {
  const [params] = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const link = useQuery({
    queryKey: ["activation", uid, token],
    queryFn: () => checkActivation(uid, token),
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
      await activate(uid, token, password);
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
          Ce lien d'activation est invalide, déjà utilisé ou expiré. Demandez à votre administrateur
          de vous renvoyer une invitation, ou, si vous avez inscrit votre entreprise, refaites
          l'inscription avec le même email pour recevoir un nouveau lien.
        </p>
        <Link to="/login">Aller à la connexion</Link>
      </>
    );
  } else if (!link.data) {
    body = <p>Vérification du lien…</p>;
  } else if (done) {
    body = (
      <>
        <p role="status">Votre compte est activé. Connectez-vous avec :</p>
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
          Bienvenue <strong>{link.data.email || link.data.username}</strong>. Choisissez votre mot
          de passe pour activer votre compte.
        </p>
        <ErrorBanner error={error} />
        <label>
          Mot de passe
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
          {busy ? "Activation…" : "Activer mon compte"}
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
        <h2>Activer mon compte</h2>
        {body}
      </div>
    </div>
  );
}
