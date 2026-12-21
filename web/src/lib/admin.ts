// Administration (§13.2 / §13.3) : société, utilisateurs, rôles & privilèges, paramètres (`CompanySetting`),
// appareils mobiles (RG-X8) et état de synchro. Comptes et mots de passe : entièrement Django.
import { api } from "./api";

export interface Company {
  id: number;
  uuid: string;
  name: string;
  code: string;
  description: string | null;
  address: string | null;
  nif: string | null;
  stat: string | null;
}

export type CompanyInput = Pick<Company, "name" | "description" | "address" | "nif" | "stat">;

export type UserStatus = "PENDING" | "ACTIVE" | "DISABLED";

export interface AppUser {
  id: number;
  /** Identifiant de connexion (= email pour les comptes invités). */
  username: string;
  email: string;
  /** Fiche utilisateur (gérée côté Django). */
  firstName: string;
  lastName: string;
  /** « Prénom Nom », vide si aucun des deux n'est renseigné. */
  fullName: string;
  phone: string;
  /** Fonction / poste : libellé libre, distinct du rôle qui donne les droits. */
  jobTitle: string;
  /** Note interne, visible des seuls administrateurs. */
  note: string;
  uuid: string;
  isActive: boolean;
  status: UserStatus;
  mustChangePassword: boolean;
  roles: string[];
  roleIds: number[];
  /** Privilège « place.all » : voit toute la société, quelles que soient ses affectations. */
  allPlaces: boolean;
  /** Lieux affectés (RG-X6). */
  storeIds: number[];
  storageIds: number[];
}

/** Champs de fiche modifiables (création et modification). */
export interface UserProfileInput {
  firstName: string;
  lastName: string;
  phone: string;
  jobTitle: string;
  note: string;
}

export const STATUS_LABEL: Record<UserStatus, string> = {
  PENDING: "Invitation envoyée",
  ACTIVE: "Actif",
  DISABLED: "Désactivé",
};

/** Rôle de la société = ensemble de privilèges (RG-X6). Le rôle système a tout. */
export interface Role {
  id: number;
  uuid: string;
  code: string;
  name: string;
  description: string;
  isSystem: boolean;
  privileges: string[];
  userCount: number;
}

export interface RoleInput {
  name: string;
  description: string;
  privileges: string[];
}

export interface PrivilegeInfo {
  code: string;
  module: string;
  label: string;
}

/** Paramètres connus (RG-X11), avec leur forme de saisie. Une clé inconnue reste éditable
 *  en texte libre : ajouter un paramètre ne demande pas de mise à jour du web. */
export type SettingKind = "percent" | "ariary" | "bool" | "choice";

export const KNOWN_SETTINGS: {
  key: string;
  label: string;
  help: string;
  kind: SettingKind;
  choices?: { value: string; label: string }[];
  default: string;
}[] = [
  {
    key: "DISCOUNT_MAX_PERCENT",
    label: "Remise maximale sans validation (%)",
    help: "Au-delà, la remise doit être validée par un responsable (RG-V7).",
    kind: "percent",
    default: "10",
  },
  {
    key: "EXPENSE_PROOF_MIN_AMOUNT",
    label: "Justificatif obligatoire à partir de (Ar)",
    help: "Montant d'une dépense à partir duquel une photo du justificatif est exigée (RG-D5).",
    kind: "ariary",
    default: "50000",
  },
  {
    key: "SYNC_CONFLICT_POLICY",
    label: "Conflits de synchronisation",
    help: "Que faire quand le serveur a une version plus récente qu'un téléphone (RG-X9).",
    kind: "choice",
    choices: [
      { value: "ASK", label: "Demander à l'utilisateur" },
      { value: "DEVICE_WINS", label: "Le téléphone l'emporte" },
      { value: "SERVER_WINS", label: "Le serveur l'emporte" },
    ],
    default: "ASK",
  },
  {
    key: "REQUIRE_PRODUCT_PHOTO",
    label: "Photo produit obligatoire",
    help: "Exiger une photo à la création d'un produit.",
    kind: "bool",
    default: "0",
  },
];

export interface Device {
  id: number;
  deviceId: string;
  storeId: number | null;
  storeName: string | null;
  isActive: boolean;
  lastSyncAt: string | null;
  createdAt: string | null;
}

export interface SyncStatusRow {
  deviceId: string;
  storeId: number | null;
  isActive: boolean;
  lastSyncAt: string | null;
  lastRun: { direction: string; table: string; status: string } | null;
}

export const admin = {
  company: {
    get: () => api.get<Company>("/company"),
    update: (body: CompanyInput) => api.put<Company>("/company", body),
  },
  users: {
    list: () => api.get<{ users: AppUser[] }>("/users"),
    /** Création : sans `password`, le serveur envoie un email d'activation ; avec `password`,
     *  mot de passe provisoire à changer à la première connexion (aucun email). */
    create: (body: UserProfileInput & { email: string; roleIds: number[]; password?: string }) =>
      api.post<AppUser & { inviteSent: boolean }>("/users", body),
    invite: (id: number) => api.post<AppUser & { inviteSent: boolean }>(`/users/${id}/invite`, {}),
    update: (
      id: number,
      body: Partial<UserProfileInput> & { email?: string; isActive?: boolean; password?: string },
    ) => api.patch<AppUser>(`/users/${id}`, body),
    addRole: (id: number, roleId: number) => api.post<AppUser>(`/users/${id}/roles`, { roleId }),
    removeRole: (id: number, roleId: number) => api.del<AppUser>(`/users/${id}/roles/${roleId}`),
    /** Remplace l'ensemble des lieux affectés (retraits logiques côté serveur). */
    setPlaces: (id: number, body: { storeIds: number[]; storageIds: number[] }) =>
      api.put<AppUser>(`/users/${id}/places`, body),
  },
  roles: {
    list: () => api.get<{ results: Role[] }>("/roles"),
    create: (body: RoleInput) => api.post<Role>("/roles", body),
    update: (id: number, body: Partial<RoleInput>) => api.patch<Role>(`/roles/${id}`, body),
    remove: (id: number) => api.del<void>(`/roles/${id}`),
  },
  privileges: () => api.get<{ privileges: PrivilegeInfo[] }>("/privileges"),
  settings: {
    get: () => api.get<Record<string, string>>("/settings"),
    set: (key: string, value: string) =>
      api.put<{ key: string; value: string }>(`/settings/${encodeURIComponent(key)}`, { value }),
  },
  devices: {
    list: () => api.get<{ devices: Device[] }>("/devices"),
    register: (body: { deviceId: string; storeId: number }) =>
      api.post<Device & { key: string }>("/devices", body),
    revoke: (id: number) => api.post<Device>(`/devices/${id}/revoke`, {}),
  },
  syncStatus: () => api.get<{ devices: SyncStatusRow[] }>("/sync/status"),
};
