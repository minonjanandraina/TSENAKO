import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { fetchMe } from "@/auth/api";
import type { Privilege } from "@/auth/privileges";
import { can, usePrivileges, useSession } from "@/auth/session";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DataTable } from "@/components/DataTable";
import { ErrorBanner } from "@/components/ErrorBanner";
import { Modal } from "@/components/Modal";
import {
  admin,
  type AppUser,
  type CompanyInput,
  type Device,
  KNOWN_SETTINGS,
  type PrivilegeInfo,
  type Role,
  type RoleInput,
  STATUS_LABEL,
  type UserProfileInput,
} from "@/lib/admin";
import { errorMessage } from "@/lib/errors";
import { useToast } from "@/lib/toast";

type Tab = "company" | "users" | "roles" | "settings" | "devices";

const TABS: { value: Tab; label: string; privileges: Privilege[] }[] = [
  { value: "company", label: "Société", privileges: ["company.manage"] },
  { value: "users", label: "Utilisateurs", privileges: ["user.manage"] },
  { value: "roles", label: "Rôles & droits", privileges: ["user.manage"] },
  { value: "settings", label: "Paramètres", privileges: ["company.manage"] },
  { value: "devices", label: "Appareils & synchro", privileges: ["device.view", "device.manage"] },
];

const formatDateTime = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—";

/** Administration (conception §5.14, §13.2/§13.3). Chaque onglet exige son privilège (RG-X6). */
export function AdminPage() {
  const privileges = usePrivileges();
  const tabs = TABS.filter((t) => can(privileges, ...t.privileges));
  const [params, setParams] = useSearchParams();
  const tab = tabs.find((t) => t.value === params.get("tab"))?.value ?? tabs[0]?.value;

  if (!tab) {
    return (
      <section>
        <h1>Administration</h1>
        <p role="alert" className="error-banner">
          Vous n'avez pas les droits requis pour cette section.
        </p>
      </section>
    );
  }

  return (
    <section className="admin-page">
      <h1>Administration</h1>
      <div className="tabs" role="tablist" style={{ flexWrap: "wrap" }}>
        {tabs.map((t) => (
          <button
            key={t.value}
            role="tab"
            aria-selected={tab === t.value}
            className={tab === t.value ? "tab active" : "tab"}
            onClick={() =>
              setParams(
                (p) => {
                  p.set("tab", t.value);
                  return p;
                },
                { replace: true },
              )
            }
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "company" && <CompanyTab />}
      {tab === "users" && <UsersTab />}
      {tab === "roles" && <RolesTab />}
      {tab === "settings" && <SettingsTab />}
      {tab === "devices" && <DevicesTab />}
    </section>
  );
}

// --- Société -----------------------------------------------------------------

function CompanyTab() {
  const toast = useToast();
  const qc = useQueryClient();
  const company = useQuery({ queryKey: ["company"], queryFn: () => admin.company.get() });
  const save = useMutation({
    mutationFn: (body: CompanyInput) => admin.company.update(body),
    onSuccess: () => {
      toast.success("Société enregistrée.");
      void qc.invalidateQueries({ queryKey: ["company"] });
      void fetchMe(); // le nom de la société est affiché dans la barre du haut
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (company.error) return <ErrorBanner error={company.error} />;
  if (!company.data) return <p>Chargement…</p>;
  return (
    <CompanyForm
      key={company.data.id}
      initial={company.data}
      pending={save.isPending}
      onSave={save.mutate}
    />
  );
}

function CompanyForm({
  initial,
  pending,
  onSave,
}: {
  initial: CompanyInput & { code: string };
  pending: boolean;
  onSave: (v: CompanyInput) => void;
}) {
  const [v, setV] = useState<CompanyInput>({
    name: initial.name,
    description: initial.description ?? "",
    address: initial.address ?? "",
    nif: initial.nif ?? "",
    stat: initial.stat ?? "",
  });
  const set = (k: keyof CompanyInput) => (e: { target: { value: string } }) =>
    setV((prev) => ({ ...prev, [k]: e.target.value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    onSave({ ...v, name: (v.name ?? "").trim() });
  }

  return (
    <form className="crud-form admin-form" onSubmit={submit}>
      <p className="muted">Code société : {initial.code}</p>
      <label className="field">
        <span className="field-label">
          Raison sociale <span className="req">*</span>
        </span>
        <input value={v.name} onChange={set("name")} required />
      </label>
      <label className="field">
        <span className="field-label">Adresse</span>
        <input value={v.address ?? ""} onChange={set("address")} />
      </label>
      <div className="row-inline">
        <label className="field" style={{ flex: 1 }}>
          <span className="field-label">NIF</span>
          <input value={v.nif ?? ""} onChange={set("nif")} />
        </label>
        <label className="field" style={{ flex: 1 }}>
          <span className="field-label">STAT</span>
          <input value={v.stat ?? ""} onChange={set("stat")} />
        </label>
      </div>
      <label className="field">
        <span className="field-label">Description</span>
        <textarea rows={3} value={v.description ?? ""} onChange={set("description")} />
      </label>
      <div className="form-actions">
        <button type="submit" disabled={pending || !v.name.trim()}>
          Enregistrer
        </button>
      </div>
    </form>
  );
}

// --- Utilisateurs --------------------------------------------------------------

const STATUS_BADGE: Record<AppUser["status"], string> = {
  PENDING: "badge badge-low",
  ACTIVE: "badge badge-approved",
  DISABLED: "badge badge-cancelled",
};

function useRoles() {
  return useQuery({ queryKey: ["roles"], queryFn: () => admin.roles.list() });
}

function UsersTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const me = useSession((s) => s.context?.user.username);
  const users = useQuery({ queryKey: ["users"], queryFn: () => admin.users.list() });
  const roles = useRoles();
  const roleByCode = (code: string) => roles.data?.results.find((r) => r.code === code);

  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AppUser | null>(null);
  const [addingRole, setAddingRole] = useState<AppUser | null>(null);
  const [password, setPassword] = useState<AppUser | null>(null);
  const [placing, setPlacing] = useState<AppUser | null>(null);
  const context = useSession((s) => s.context);
  const storeName = (id: number) => context?.stores.find((s) => s.id === id)?.name ?? `#${id}`;
  const storageName = (id: number) => context?.storages.find((s) => s.id === id)?.name ?? `#${id}`;
  const [deactivating, setDeactivating] = useState<AppUser | null>(null);

  const refresh = () => qc.invalidateQueries({ queryKey: ["users"] });
  const onError = (e: unknown) => toast.error(errorMessage(e));

  const removeRole = useMutation({
    mutationFn: ({ user, role }: { user: AppUser; role: Role }) =>
      admin.users.removeRole(user.id, role.id),
    onSuccess: () => {
      toast.success("Rôle retiré.");
      void refresh();
      void qc.invalidateQueries({ queryKey: ["roles"] });
    },
    onError,
  });
  const setActive = useMutation({
    mutationFn: ({ user, active }: { user: AppUser; active: boolean }) =>
      admin.users.update(user.id, { isActive: active }),
    onSuccess: (u) => {
      toast.success(u.isActive ? "Utilisateur réactivé." : "Utilisateur désactivé.");
      setDeactivating(null);
      void refresh();
    },
    onError,
  });
  const resend = useMutation({
    mutationFn: (user: AppUser) => admin.users.invite(user.id),
    onSuccess: (u) =>
      u.inviteSent
        ? toast.success(`Invitation renvoyée à ${u.email}.`)
        : toast.error("L'email n'a pas pu partir : vérifiez la configuration d'envoi."),
    onError,
  });

  return (
    <>
      <div className="page-header">
        <p className="muted" style={{ margin: 0 }}>
          À la création, l'utilisateur reçoit un email pour activer son compte, ou vous lui donnez
          un mot de passe provisoire qu'il changera à sa première connexion. Un utilisateur
          désactivé ne peut plus se connecter mais reste l'auteur de ses documents (RG-X2).
        </p>
        <button onClick={() => setCreating(true)}>Nouvel utilisateur</button>
      </div>
      <DataTable<AppUser>
        rows={users.data?.users}
        isLoading={users.isLoading}
        error={users.error}
        emptyLabel="Aucun utilisateur."
        columns={[
          {
            key: "fullName",
            header: "Nom",
            render: (u) => (
              <>
                {u.fullName || <span className="muted">—</span>}
                {u.username === me && <span className="muted"> (vous)</span>}
                {u.jobTitle && <div className="field-help">{u.jobTitle}</div>}
              </>
            ),
          },
          { key: "username", header: "Identifiant" },
          {
            key: "phone",
            header: "Téléphone",
            render: (u) => u.phone || <span className="muted">—</span>,
          },
          {
            key: "roles",
            header: "Rôles",
            render: (u) =>
              u.roles.length === 0 ? (
                <span className="muted">Aucun rôle</span>
              ) : (
                <span className="chips">
                  {u.roles.map((code) => {
                    const role = roleByCode(code);
                    const label = role?.name ?? code;
                    return (
                      <span key={code} className="chip">
                        {label}
                        {role && !(u.username === me && role.isSystem) && (
                          <button
                            type="button"
                            className="chip-remove"
                            aria-label={`Retirer le rôle ${label} à ${u.username}`}
                            disabled={removeRole.isPending}
                            onClick={() => removeRole.mutate({ user: u, role })}
                          >
                            ×
                          </button>
                        )}
                      </span>
                    );
                  })}
                </span>
              ),
          },
          {
            key: "places",
            header: "Lieux",
            render: (u) => <PlacesCell user={u} storeName={storeName} storageName={storageName} />,
          },
          {
            key: "status",
            header: "Statut",
            render: (u) => (
              <>
                <span className={STATUS_BADGE[u.status]}>{STATUS_LABEL[u.status]}</span>
                {u.mustChangePassword && u.status === "ACTIVE" && (
                  <span className="field-help"> mot de passe à changer</span>
                )}
              </>
            ),
          },
        ]}
        rowActions={(u) => (
          <span className="row-actions">
            <button className="btn-link" onClick={() => setEditing(u)}>
              Modifier
            </button>
            {u.status === "PENDING" && (
              <button
                className="btn-link"
                disabled={resend.isPending}
                onClick={() => resend.mutate(u)}
              >
                Renvoyer l'invitation
              </button>
            )}
            <button className="btn-link" onClick={() => setPlacing(u)}>
              Lieux
            </button>
            <button className="btn-link" onClick={() => setAddingRole(u)}>
              Ajouter un rôle
            </button>
            {u.username !== me && (
              <button className="btn-link" onClick={() => setPassword(u)}>
                {u.status === "PENDING" ? "Définir un mot de passe" : "Modifier le mot de passe"}
              </button>
            )}
            {u.username !== me &&
              (u.isActive ? (
                <button className="btn-link btn-danger" onClick={() => setDeactivating(u)}>
                  Désactiver
                </button>
              ) : (
                <button
                  className="btn-link"
                  onClick={() => setActive.mutate({ user: u, active: true })}
                >
                  Réactiver
                </button>
              ))}
          </span>
        )}
      />

      {creating && <UserDialog user={null} onClose={() => setCreating(false)} />}
      {editing && <UserDialog user={editing} onClose={() => setEditing(null)} />}
      {addingRole && <AddRoleDialog user={addingRole} onClose={() => setAddingRole(null)} />}
      {password && <PasswordDialog user={password} onClose={() => setPassword(null)} />}
      {placing && <PlacesDialog user={placing} onClose={() => setPlacing(null)} />}
      {deactivating && (
        <ConfirmDialog
          title={`Désactiver ${deactivating.username}`}
          confirmLabel="Désactiver"
          danger
          pending={setActive.isPending}
          onConfirm={() => setActive.mutate({ user: deactivating, active: false })}
          onClose={() => setDeactivating(null)}
        >
          <p>
            {deactivating.username} ne pourra plus se connecter, ni sur le web ni sur le téléphone.
            {deactivating.status === "PENDING" &&
              " Son lien d'activation ne fonctionnera plus."}{" "}
            Vous pourrez le réactiver plus tard.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

const MIN_PASSWORD = 8;

function RoleCheckboxes({
  roles,
  selected,
  onChange,
}: {
  roles: Role[];
  selected: number[];
  onChange: (ids: number[]) => void;
}) {
  return (
    <>
      {roles.map((r) => (
        <label key={r.id} className="field-inline field">
          <input
            type="checkbox"
            className="checkbox"
            checked={selected.includes(r.id)}
            onChange={(e) =>
              onChange(e.target.checked ? [...selected, r.id] : selected.filter((x) => x !== r.id))
            }
          />
          {r.name}
        </label>
      ))}
    </>
  );
}

const EMPTY_PROFILE: UserProfileInput = {
  firstName: "",
  lastName: "",
  phone: "",
  jobTitle: "",
  note: "",
};

/** Fiche utilisateur : création (`user === null`) ou modification. À la création, choix entre
 *  invitation par email et mot de passe provisoire (à changer à la première connexion). Les
 *  rôles, lieux, mot de passe et activation d'un compte existant ont leurs propres actions. */
function UserDialog({ user, onClose }: { user: AppUser | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useRoles();
  const isNew = user === null;
  const [profile, setProfile] = useState<UserProfileInput>(
    user
      ? {
          firstName: user.firstName,
          lastName: user.lastName,
          phone: user.phone,
          jobTitle: user.jobTitle,
          note: user.note,
        }
      : EMPTY_PROFILE,
  );
  const [email, setEmail] = useState(user?.email ?? "");
  const [roleIds, setRoleIds] = useState<number[]>([]);
  const [mode, setMode] = useState<"invite" | "password">("invite");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const emailChanged = !isNew && email.trim().toLowerCase() !== (user.email ?? "").toLowerCase();
  const field = (key: keyof UserProfileInput) => ({
    value: profile[key],
    onChange: (e: { target: { value: string } }) =>
      setProfile((p) => ({ ...p, [key]: e.target.value })),
  });

  const save = useMutation({
    mutationFn: () => {
      if (!isNew)
        // L'email n'est envoyé que s'il change (un ancien compte peut ne pas en avoir).
        return admin.users.update(user.id, {
          ...profile,
          ...(emailChanged ? { email: email.trim() } : {}),
        });
      return admin.users.create({
        ...profile,
        email: email.trim(),
        roleIds,
        ...(mode === "password" ? { password } : {}),
      });
    },
    onSuccess: (u) => {
      const sent = (u as AppUser & { inviteSent?: boolean }).inviteSent;
      if (!isNew) toast.success("Fiche utilisateur enregistrée.");
      else if (mode === "password")
        toast.success(
          "Utilisateur créé. Donnez-lui son mot de passe provisoire : il devra le changer à la première connexion.",
        );
      else if (sent) toast.success(`Invitation envoyée à ${u.email}.`);
      else toast.error("Compte créé, mais l'email n'a pas pu partir : renvoyez l'invitation.");
      void qc.invalidateQueries({ queryKey: ["users"] });
      void qc.invalidateQueries({ queryKey: ["roles"] });
      onClose();
    },
    onError: (e) => setError(errorMessage(e)),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!profile.firstName.trim() || !profile.lastName.trim())
      return setError("Prénom et nom obligatoires.");
    if (!email.trim() && (isNew || user.email)) return setError("Adresse email obligatoire.");
    if (isNew && roleIds.length === 0) return setError("Choisissez au moins un rôle.");
    if (isNew && mode === "password" && password.length < MIN_PASSWORD)
      return setError(`Mot de passe provisoire : ${MIN_PASSWORD} caractères minimum.`);
    setError(null);
    save.mutate();
  }

  const submitLabel = !isNew
    ? "Enregistrer"
    : mode === "password"
      ? "Créer l'utilisateur"
      : "Envoyer l'invitation";

  return (
    <Modal
      title={isNew ? "Nouvel utilisateur" : `Modifier ${user.fullName || user.username}`}
      open
      onClose={onClose}
    >
      <form className="crud-form" onSubmit={submit} noValidate>
        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}
        <div className="form-sections">
          <fieldset className="form-section">
            <legend>Identité</legend>
            <label className="field">
              <span className="field-label">
                Prénom <span className="req">*</span>
              </span>
              <input {...field("firstName")} autoComplete="off" />
            </label>
            <label className="field">
              <span className="field-label">
                Nom <span className="req">*</span>
              </span>
              <input {...field("lastName")} autoComplete="off" />
            </label>
            <label className="field">
              <span className="field-label">Fonction / poste</span>
              <input {...field("jobTitle")} placeholder="ex. Caissière du soir" />
              <span className="field-help">Libellé libre ; les droits viennent des rôles.</span>
            </label>
          </fieldset>

          <fieldset className="form-section">
            <legend>Contact et connexion</legend>
            <label className="field">
              <span className="field-label">
                Adresse email <span className="req">*</span>
              </span>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="off"
              />
              <span className="field-help">
                {emailChanged
                  ? "Attention : l'email est l'identifiant, la connexion se fera avec la nouvelle adresse."
                  : "Elle sert d'identifiant de connexion."}
              </span>
            </label>
            <label className="field">
              <span className="field-label">Téléphone</span>
              <input {...field("phone")} type="tel" placeholder="ex. +261 34 12 345 67" />
            </label>
          </fieldset>

          {isNew && (
            <fieldset className="form-section">
              <legend>Accès</legend>
              <fieldset className="field">
                <legend className="field-label">
                  Rôles <span className="req">*</span>
                </legend>
                <RoleCheckboxes
                  roles={roles.data?.results ?? []}
                  selected={roleIds}
                  onChange={setRoleIds}
                />
              </fieldset>
              <fieldset className="field">
                <legend className="field-label">Première connexion</legend>
                <label className="field-inline field">
                  <input
                    type="radio"
                    name="mode"
                    checked={mode === "invite"}
                    onChange={() => setMode("invite")}
                  />
                  Envoyer une invitation par email (lien valable 48 h)
                </label>
                <label className="field-inline field">
                  <input
                    type="radio"
                    name="mode"
                    checked={mode === "password"}
                    onChange={() => setMode("password")}
                  />
                  Définir un mot de passe provisoire
                </label>
                {mode === "password" && (
                  <label className="field">
                    <span className="field-label">
                      Mot de passe provisoire <span className="req">*</span>
                    </span>
                    <input
                      type={showPassword ? "text" : "password"}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      autoComplete="new-password"
                    />
                    <span className="field-help">
                      {MIN_PASSWORD} caractères minimum. À changer à la première connexion ; aucun
                      email n'est envoyé.
                    </span>
                  </label>
                )}
                {mode === "password" && (
                  <label className="field field-inline">
                    <input
                      type="checkbox"
                      className="checkbox"
                      checked={showPassword}
                      onChange={(e) => setShowPassword(e.target.checked)}
                    />
                    Afficher le mot de passe
                  </label>
                )}
              </fieldset>
            </fieldset>
          )}

          <fieldset className="form-section">
            <legend>Note interne</legend>
            <label className="field">
              <span className="field-label">Note</span>
              <textarea {...field("note")} rows={4} />
              <span className="field-help">Visible des seuls administrateurs.</span>
            </label>
          </fieldset>
        </div>
        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Annuler
          </button>
          <button type="submit" disabled={save.isPending}>
            {save.isPending ? "Enregistrement…" : submitLabel}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function PlacesCell({
  user,
  storeName,
  storageName,
}: {
  user: AppUser;
  storeName: (id: number) => string;
  storageName: (id: number) => string;
}) {
  if (user.allPlaces) {
    return <span className="muted">Toute la société</span>;
  }
  const names = [...user.storeIds.map(storeName), ...user.storageIds.map(storageName)];
  if (names.length === 0) {
    return user.roles.length > 0 ? (
      <span className="badge badge-low" title="Ce compte ne peut travailler nulle part (RG-X6)">
        Aucun lieu
      </span>
    ) : (
      <span className="muted">—</span>
    );
  }
  return <span>{names.join(", ")}</span>;
}

/** Affectation aux points de vente et dépôts (RG-X6) ; sans effet avec le privilège place.all. */
function PlacesDialog({ user, onClose }: { user: AppUser; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const context = useSession((s) => s.context);
  const [stores, setStores] = useState<number[]>(user.storeIds);
  const [storages, setStorages] = useState<number[]>(user.storageIds);
  const save = useMutation({
    mutationFn: () => admin.users.setPlaces(user.id, { storeIds: stores, storageIds: storages }),
    onSuccess: () => {
      toast.success("Lieux enregistrés.");
      void qc.invalidateQueries({ queryKey: ["users"] });
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const toggle = (list: number[], set: (v: number[]) => void, id: number, on: boolean) =>
    set(on ? [...list, id] : list.filter((x) => x !== id));

  return (
    <Modal title={`Lieux de ${user.username}`} open onClose={onClose}>
      <form
        className="crud-form"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <p className="muted">
          {user.allPlaces
            ? "Ses rôles donnent accès à tous les lieux. Les affectations n'ont d'effet que s'il perd ce droit."
            : "L'utilisateur ne travaille que dans les points de vente (ventes, caisse) et dépôts (stock, achats) cochés. Sans aucun lieu, le compte ne peut rien faire."}
        </p>
        <fieldset className="field">
          <legend className="field-label">Points de vente</legend>
          {(context?.stores ?? []).map((s) => (
            <label key={s.id} className="field field-inline">
              <input
                type="checkbox"
                className="checkbox"
                checked={stores.includes(s.id)}
                onChange={(e) => toggle(stores, setStores, s.id, e.target.checked)}
              />
              {s.name}
            </label>
          ))}
        </fieldset>
        <fieldset className="field">
          <legend className="field-label">Dépôts</legend>
          {(context?.storages ?? []).map((s) => (
            <label key={s.id} className="field field-inline">
              <input
                type="checkbox"
                className="checkbox"
                checked={storages.includes(s.id)}
                onChange={(e) => toggle(storages, setStorages, s.id, e.target.checked)}
              />
              {s.name}
            </label>
          ))}
        </fieldset>
        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Annuler
          </button>
          <button type="submit" disabled={save.isPending}>
            Enregistrer
          </button>
        </div>
      </form>
    </Modal>
  );
}

function AddRoleDialog({ user, onClose }: { user: AppUser; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useRoles();
  const available = (roles.data?.results ?? []).filter((r) => !user.roleIds.includes(r.id));
  const [picked, setPicked] = useState<number | "">("");
  const roleId = picked === "" ? available[0]?.id : picked;
  const add = useMutation({
    mutationFn: () => admin.users.addRole(user.id, roleId as number),
    onSuccess: () => {
      toast.success("Rôle attribué.");
      void qc.invalidateQueries({ queryKey: ["users"] });
      void qc.invalidateQueries({ queryKey: ["roles"] });
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Modal title={`Ajouter un rôle à ${user.username}`} open onClose={onClose}>
      {roles.isLoading ? (
        <p>Chargement…</p>
      ) : available.length === 0 ? (
        <p>Cet utilisateur a déjà tous les rôles.</p>
      ) : (
        <form
          className="crud-form"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <label className="field">
            <span className="field-label">Rôle</span>
            <select value={roleId} onChange={(e) => setPicked(Number(e.target.value))}>
              {available.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          <div className="form-actions">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Annuler
            </button>
            <button type="submit" disabled={add.isPending}>
              Attribuer
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** Réinitialisation par l'administrateur : l'utilisateur devra en choisir un nouveau. */
function PasswordDialog({ user, onClose }: { user: AppUser; onClose: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const pending = user.status === "PENDING";
  const save = useMutation({
    mutationFn: () => admin.users.update(user.id, { password }),
    onSuccess: () => {
      toast.success(
        "Mot de passe enregistré : l'utilisateur devra le changer à sa prochaine connexion.",
      );
      void qc.invalidateQueries({ queryKey: ["users"] });
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const tooShort = password.length < MIN_PASSWORD;

  return (
    <Modal
      title={`${pending ? "Définir" : "Modifier"} le mot de passe de ${user.fullName || user.username}`}
      open
      onClose={onClose}
    >
      <form
        className="crud-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (!tooShort) save.mutate();
        }}
      >
        <label className="field">
          <span className="field-label">Mot de passe provisoire</span>
          <input
            type={visible ? "text" : "password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
          />
          <span className="field-help">
            {MIN_PASSWORD} caractères minimum. Transmettez-le à l'utilisateur : le changement de mot
            de passe lui sera imposé dès sa prochaine connexion.
            {pending && " Son lien d'invitation ne fonctionnera plus."}
          </span>
        </label>
        <label className="field field-inline">
          <input
            type="checkbox"
            className="checkbox"
            checked={visible}
            onChange={(e) => setVisible(e.target.checked)}
          />
          Afficher le mot de passe
        </label>
        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Annuler
          </button>
          <button type="submit" disabled={save.isPending || tooShort}>
            Enregistrer
          </button>
        </div>
      </form>
    </Modal>
  );
}

// --- Rôles & droits ----------------------------------------------------------

function RolesTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useRoles();
  const [editing, setEditing] = useState<Role | "new" | null>(null);
  const [deleting, setDeleting] = useState<Role | null>(null);
  const remove = useMutation({
    mutationFn: (id: number) => admin.roles.remove(id),
    onSuccess: () => {
      toast.success("Rôle supprimé.");
      setDeleting(null);
      void qc.invalidateQueries({ queryKey: ["roles"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <>
      <div className="page-header">
        <p className="muted" style={{ margin: 0 }}>
          Un rôle regroupe les actions autorisées. Modifier un rôle change aussitôt les droits de
          tous ceux qui l'ont. « Propriétaire » a tous les droits et ne se modifie pas.
        </p>
        <button onClick={() => setEditing("new")}>Nouveau rôle</button>
      </div>
      <DataTable<Role>
        rows={roles.data?.results}
        isLoading={roles.isLoading}
        error={roles.error}
        emptyLabel="Aucun rôle."
        columns={[
          {
            key: "name",
            header: "Rôle",
            render: (r) => (
              <>
                <strong>{r.name}</strong>
                {r.description && <div className="field-help">{r.description}</div>}
              </>
            ),
          },
          {
            key: "privileges",
            header: "Droits",
            render: (r) => (r.isSystem ? "Tous" : `${r.privileges.length} action(s)`),
          },
          { key: "userCount", header: "Utilisateurs" },
        ]}
        rowActions={(r) =>
          r.isSystem ? (
            <span className="muted">Verrouillé</span>
          ) : (
            <span className="row-actions">
              <button className="btn-link" onClick={() => setEditing(r)}>
                Modifier
              </button>
              <button
                className="btn-link btn-danger"
                disabled={r.userCount > 0}
                title={r.userCount > 0 ? "Retirez d'abord ce rôle aux utilisateurs" : undefined}
                onClick={() => setDeleting(r)}
              >
                Supprimer
              </button>
            </span>
          )
        }
      />
      {editing && (
        <RoleDialog role={editing === "new" ? null : editing} onClose={() => setEditing(null)} />
      )}
      {deleting && (
        <ConfirmDialog
          title={`Supprimer le rôle ${deleting.name}`}
          confirmLabel="Supprimer"
          danger
          pending={remove.isPending}
          onConfirm={() => remove.mutate(deleting.id)}
          onClose={() => setDeleting(null)}
        >
          <p>Ce rôle ne pourra plus être attribué.</p>
        </ConfirmDialog>
      )}
    </>
  );
}

/** Création / modification d'un rôle : cases à cocher par module (catalogue serveur).
 *  On ne peut cocher que des droits que l'on détient soi-même (pas d'escalade). */
function RoleDialog({ role, onClose }: { role: Role | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const mine = usePrivileges();
  const catalog = useQuery({ queryKey: ["privileges"], queryFn: () => admin.privileges() });
  const [v, setV] = useState<RoleInput>({
    name: role?.name ?? "",
    description: role?.description ?? "",
    privileges: role?.privileges ?? [],
  });
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => {
      const body = { ...v, name: v.name.trim() };
      return role ? admin.roles.update(role.id, body) : admin.roles.create(body);
    },
    onSuccess: () => {
      toast.success(role ? "Rôle modifié." : "Rôle créé.");
      void qc.invalidateQueries({ queryKey: ["roles"] });
      void qc.invalidateQueries({ queryKey: ["users"] });
      void fetchMe(); // si l'on a soi-même ce rôle, ses droits changent
      onClose();
    },
    onError: (e) => setError(errorMessage(e)),
  });

  const modules: [string, PrivilegeInfo[]][] = [];
  for (const p of catalog.data?.privileges ?? []) {
    const group = modules.find(([m]) => m === p.module);
    if (group) group[1].push(p);
    else modules.push([p.module, [p]]);
  }
  const toggle = (code: string, on: boolean) =>
    setV((prev) => ({
      ...prev,
      privileges: on ? [...prev.privileges, code] : prev.privileges.filter((c) => c !== code),
    }));
  const toggleModule = (items: PrivilegeInfo[], on: boolean) =>
    setV((prev) => {
      const codes = items.map((p) => p.code).filter((c) => !on || mine?.includes(c));
      const rest = prev.privileges.filter((c) => !codes.includes(c));
      return { ...prev, privileges: on ? [...rest, ...codes] : rest };
    });

  return (
    <Modal title={role ? `Modifier le rôle ${role.name}` : "Nouveau rôle"} open onClose={onClose}>
      <form
        className="crud-form"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          save.mutate();
        }}
      >
        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}
        <label className="field">
          <span className="field-label">
            Nom <span className="req">*</span>
          </span>
          <input
            value={v.name}
            onChange={(e) => setV({ ...v, name: e.target.value })}
            placeholder="ex. Caissier du soir"
            required
          />
        </label>
        <label className="field">
          <span className="field-label">Description</span>
          <input
            value={v.description}
            onChange={(e) => setV({ ...v, description: e.target.value })}
          />
        </label>
        {catalog.error && <ErrorBanner error={catalog.error} />}
        <div className="privilege-grid">
          {modules.map(([module, items]) => {
            const all = items.every((p) => v.privileges.includes(p.code));
            return (
              <fieldset key={module} className="field privilege-module">
                <legend className="field-label">
                  <label className="field-inline">
                    <input
                      type="checkbox"
                      className="checkbox"
                      checked={all}
                      aria-label={`Tout le module ${module}`}
                      onChange={(e) => toggleModule(items, e.target.checked)}
                    />
                    {module}
                  </label>
                </legend>
                {items.map((p) => {
                  const locked = !mine?.includes(p.code) && !v.privileges.includes(p.code);
                  return (
                    <label
                      key={p.code}
                      className="field field-inline"
                      title={
                        locked
                          ? "Vous n'avez pas ce droit : vous ne pouvez pas l'accorder"
                          : undefined
                      }
                    >
                      <input
                        type="checkbox"
                        className="checkbox"
                        checked={v.privileges.includes(p.code)}
                        disabled={locked}
                        onChange={(e) => toggle(p.code, e.target.checked)}
                      />
                      {p.label}
                    </label>
                  );
                })}
              </fieldset>
            );
          })}
        </div>
        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Annuler
          </button>
          <button type="submit" disabled={save.isPending || !v.name.trim()}>
            {role ? "Enregistrer" : "Créer le rôle"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

// --- Paramètres --------------------------------------------------------------

function SettingsTab() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => admin.settings.get() });
  if (settings.error) return <ErrorBanner error={settings.error} />;
  if (!settings.data) return <p>Chargement…</p>;
  const known = new Set(KNOWN_SETTINGS.map((s) => s.key));
  const others = Object.keys(settings.data)
    .filter((k) => !known.has(k))
    .sort();

  return (
    <div className="settings-list">
      {KNOWN_SETTINGS.map((spec) => (
        <SettingRow
          key={spec.key}
          settingKey={spec.key}
          label={spec.label}
          help={spec.help}
          kind={spec.kind}
          choices={spec.choices}
          current={settings.data[spec.key] ?? spec.default}
          isDefault={settings.data[spec.key] === undefined}
        />
      ))}
      {others.length > 0 && <h2>Autres paramètres</h2>}
      {others.map((k) => (
        <SettingRow key={k} settingKey={k} label={k} kind="text" current={settings.data[k]} />
      ))}
    </div>
  );
}

function SettingRow({
  settingKey,
  label,
  help,
  kind,
  choices,
  current,
  isDefault,
}: {
  settingKey: string;
  label: string;
  help?: string;
  kind: string;
  choices?: { value: string; label: string }[];
  current: string;
  isDefault?: boolean;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [value, setValue] = useState(current);
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => admin.settings.set(settingKey, value.trim()),
    onSuccess: () => {
      toast.success("Paramètre enregistré.");
      void qc.invalidateQueries({ queryKey: ["settings"] });
      void fetchMe(); // les écrans lisent les paramètres dans le contexte de session
    },
    onError: (e) => setError(errorMessage(e)),
  });

  // Anticipation côté client ; le serveur revalide (RG-X11).
  function validate(): string | null {
    const v = value.trim();
    if (v === "") return "Valeur obligatoire.";
    if (kind === "percent" && !(Number(v) >= 0 && Number(v) <= 100)) return "Entre 0 et 100.";
    if (kind === "ariary" && !/^\d+$/.test(v)) return "Montant entier en Ariary (sans décimale).";
    return null;
  }

  const id = `setting-${settingKey}`;
  let input;
  if (kind === "bool") {
    input = (
      <select
        id={id}
        value={value === "true" ? "1" : value === "false" ? "0" : value}
        onChange={(e) => setValue(e.target.value)}
      >
        <option value="1">Oui</option>
        <option value="0">Non</option>
      </select>
    );
  } else if (kind === "choice") {
    input = (
      <select id={id} value={value} onChange={(e) => setValue(e.target.value)}>
        {choices?.map((c) => (
          <option key={c.value} value={c.value}>
            {c.label}
          </option>
        ))}
      </select>
    );
  } else {
    input = (
      <input
        id={id}
        inputMode={kind === "percent" || kind === "ariary" ? "decimal" : undefined}
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
    );
  }

  return (
    <form
      className="setting-row"
      onSubmit={(e) => {
        e.preventDefault();
        const err = validate();
        setError(err);
        if (!err) save.mutate();
      }}
    >
      <div className="setting-text">
        <label htmlFor={id} className="field-label">
          <strong>{label}</strong>
        </label>
        {help && <div className="field-help">{help}</div>}
        {isDefault && <div className="field-help">Valeur par défaut (non encore enregistrée).</div>}
        {error && (
          <div className="field-error" role="alert">
            {error}
          </div>
        )}
      </div>
      <div className="setting-input">
        {input}
        <button type="submit" disabled={save.isPending || (value === current && !isDefault)}>
          Enregistrer
        </button>
      </div>
    </form>
  );
}

// --- Appareils & synchro (RG-X8) ---------------------------------------------

const DIRECTION_LABEL: Record<string, string> = { PUSH: "Envoi", PULL: "Réception" };
const RUN_STATUS_LABEL: Record<string, string> = {
  OK: "OK",
  PARTIAL: "partiel (lignes rejetées)",
  ERROR: "erreur",
};

function DevicesTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const context = useSession((s) => s.context);
  const canManage = can(context?.privileges, "device.manage");
  const devices = useQuery({ queryKey: ["devices"], queryFn: () => admin.devices.list() });
  const status = useQuery({ queryKey: ["sync-status"], queryFn: () => admin.syncStatus() });
  const lastRun = (deviceId: string) =>
    status.data?.devices.find((d) => d.deviceId === deviceId)?.lastRun ?? null;

  const [registering, setRegistering] = useState(false);
  const [revoking, setRevoking] = useState<Device | null>(null);
  const revoke = useMutation({
    mutationFn: (id: number) => admin.devices.revoke(id),
    onSuccess: () => {
      toast.success("Appareil révoqué : il ne peut plus synchroniser.");
      setRevoking(null);
      void qc.invalidateQueries({ queryKey: ["devices"] });
      void qc.invalidateQueries({ queryKey: ["sync-status"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const busyStores = new Set(
    (devices.data?.devices ?? []).filter((d) => d.isActive).map((d) => d.storeId),
  );

  return (
    <>
      <div className="page-header">
        <p className="muted" style={{ margin: 0 }}>
          Un seul téléphone actif par point de vente (RG-X8). Révoquez un appareil perdu ou remplacé
          pour libérer son point de vente.
        </p>
        {canManage && <button onClick={() => setRegistering(true)}>Enregistrer un appareil</button>}
      </div>
      <DataTable<Device>
        rows={devices.data?.devices}
        isLoading={devices.isLoading}
        error={devices.error}
        emptyLabel="Aucun appareil enregistré."
        columns={[
          { key: "deviceId", header: "Appareil" },
          {
            key: "storeName",
            header: "Point de vente",
            render: (d) => d.storeName ?? "—",
          },
          {
            key: "isActive",
            header: "Statut",
            render: (d) => (
              <span className={d.isActive ? "badge badge-approved" : "badge badge-cancelled"}>
                {d.isActive ? "Actif" : "Révoqué"}
              </span>
            ),
          },
          {
            key: "lastSyncAt",
            header: "Dernière synchro",
            render: (d) => formatDateTime(d.lastSyncAt),
          },
          {
            key: "lastRun",
            header: "Dernier échange",
            render: (d) => {
              const run = lastRun(d.deviceId);
              if (!run) return <span className="muted">—</span>;
              return (
                <span className={run.status === "OK" ? undefined : "field-error"}>
                  {DIRECTION_LABEL[run.direction] ?? run.direction} · {run.table} ·{" "}
                  {RUN_STATUS_LABEL[run.status] ?? run.status}
                </span>
              );
            },
          },
        ]}
        rowActions={
          canManage
            ? (d) =>
                d.isActive ? (
                  <button className="btn-link btn-danger" onClick={() => setRevoking(d)}>
                    Révoquer
                  </button>
                ) : null
            : undefined
        }
      />

      {registering && (
        <RegisterDeviceDialog
          stores={(context?.stores ?? []).filter((s) => !busyStores.has(s.id))}
          onClose={() => setRegistering(false)}
        />
      )}
      {revoking && (
        <ConfirmDialog
          title={`Révoquer ${revoking.deviceId}`}
          confirmLabel="Révoquer"
          danger
          pending={revoke.isPending}
          onConfirm={() => revoke.mutate(revoking.id)}
          onClose={() => setRevoking(null)}
        >
          <p>
            Le téléphone ne pourra plus synchroniser. Les ventes qu'il n'a pas encore envoyées
            resteront sur l'appareil. Le point de vente {revoking.storeName ?? ""} pourra recevoir
            un nouvel appareil.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function RegisterDeviceDialog({
  stores,
  onClose,
}: {
  stores: { id: number; name: string }[];
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [deviceId, setDeviceId] = useState("");
  const [storeId, setStoreId] = useState<number | "">(stores[0]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState<string | null>(null);
  const register = useMutation({
    mutationFn: () =>
      admin.devices.register({ deviceId: deviceId.trim(), storeId: Number(storeId) }),
    onSuccess: (d) => {
      setKey(d.key);
      void qc.invalidateQueries({ queryKey: ["devices"] });
      void qc.invalidateQueries({ queryKey: ["sync-status"] });
    },
    onError: (e) => setError(errorMessage(e)),
  });

  if (key) {
    return (
      <Modal title="Appareil enregistré" open onClose={onClose}>
        <p>Saisissez cette clé sur le téléphone pour activer la synchronisation :</p>
        <p className="device-key" aria-label="Clé de l'appareil">
          {key}
        </p>
        <p className="field-help">
          Elle n'est affichée qu'ici : ne la partagez pas. En cas de perte du téléphone, révoquez
          l'appareil.
        </p>
        <div className="form-actions">
          <button type="button" onClick={onClose}>
            Terminé
          </button>
        </div>
      </Modal>
    );
  }

  return (
    <Modal title="Enregistrer un appareil" open onClose={onClose}>
      {stores.length === 0 ? (
        <p>
          Tous les points de vente ont déjà un appareil actif. Révoquez-en un pour en enregistrer un
          nouveau (RG-X8).
        </p>
      ) : (
        <form
          className="crud-form"
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            register.mutate();
          }}
        >
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
          <label className="field">
            <span className="field-label">
              Identifiant de l'appareil <span className="req">*</span>
            </span>
            <input value={deviceId} onChange={(e) => setDeviceId(e.target.value)} required />
            <span className="field-help">
              Identifiant unique du téléphone, fourni par l'application mobile.
            </span>
          </label>
          <label className="field">
            <span className="field-label">Point de vente</span>
            <select value={storeId} onChange={(e) => setStoreId(Number(e.target.value))}>
              {stores.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <div className="form-actions">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Annuler
            </button>
            <button type="submit" disabled={register.isPending || !deviceId.trim()}>
              Enregistrer
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
