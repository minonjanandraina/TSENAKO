// Modèle d'erreur de l'API (§13.1) : { code, rule, message, details }.
export interface ApiErrorBody {
  code?: string;
  rule?: string;
  message?: string;
  detail?: string; // DRF renvoie parfois "detail"
  details?: unknown;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  rule?: string;
  details?: unknown;
  /** Vrai si le serveur a fourni un message (sinon `message` est un libellé générique). */
  hasServerMessage: boolean;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message ?? body.detail ?? `Erreur ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.hasServerMessage = Boolean(body.message ?? body.detail);
    this.code = body.code;
    this.rule = body.rule;
    this.details = body.details;
  }
}

// Libellés traduits pour quelques règles fréquentes ; sinon on affiche message/detail.
const RULE_LABELS: Record<string, string> = {
  "RG-S3": "Stock insuffisant pour cette opération.",
  "RG-C5": "Solde de caisse ou de coffre insuffisant.",
  "RG-V6": "Plafond de crédit du client dépassé.",
  "RG-V7": "Remise au-delà du seuil : validation d'un responsable requise.",
  "RG-K4": "Période comptable clôturée : opération impossible.",
  "RG-X6": "Vous n'avez pas les droits requis pour cette action.",
};

// Codes portant une règle générique mais un message précis du serveur, à afficher tel quel
// (ex. RG-X6 « vous ne pouvez pas retirer votre propre rôle propriétaire »).
const SPECIFIC_CODES = new Set([
  "SELF_LOCKOUT",
  "LAST_OWNER",
  "INVALID_SETTING",
  "DEVICE_CONFLICT",
  "PLACE_FORBIDDEN",
  // Gestion des utilisateurs et des rôles : messages précis du serveur.
  "BAD_REQUEST",
  "CONFLICT",
  "NOT_FOUND",
  "PRIVILEGE_ESCALATION",
  "SYSTEM_ROLE",
  "ROLE_IN_USE",
  "UNKNOWN_PRIVILEGE",
  "NOT_PENDING",
  "INVALID_LINK",
  "WEAK_PASSWORD",
  "SAME_PASSWORD",
  "WRONG_PASSWORD",
  "PASSWORD_CHANGE_REQUIRED",
]);

// Codes applicatifs dont le message serveur n'est pas destiné à l'utilisateur final.
const CODE_LABELS: Record<string, string> = {
  NETWORK: "Serveur injoignable. Vérifiez la connexion puis réessayez.",
  BAD_RESPONSE: "Réponse du serveur illisible. Réessayez plus tard.",
  NO_ACCOUNT: "Aucun compte n'est lié à cet utilisateur.",
};

// Repli par statut HTTP (§13.1) quand le serveur ne donne ni règle connue ni message.
const STATUS_LABELS: Record<number, string> = {
  401: "Session expirée : veuillez vous reconnecter.",
  403: "Vous n'avez pas le droit d'effectuer cette action.",
  404: "Élément introuvable (supprimé ou d'une autre société).",
  409: "Conflit : la donnée a été modifiée entre-temps ou existe déjà. Rechargez puis réessayez.",
  422: "Opération refusée par une règle de gestion.",
  429: "Trop de tentatives depuis cette connexion : réessayez dans un moment.",
};

/** Message lisible pour l'utilisateur à partir d'une erreur quelconque. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code && CODE_LABELS[err.code]) return CODE_LABELS[err.code];
    if (err.rule && RULE_LABELS[err.rule] && !SPECIFIC_CODES.has(err.code ?? "")) {
      return RULE_LABELS[err.rule];
    }
    if (err.hasServerMessage) return err.message;
    if (STATUS_LABELS[err.status]) return STATUS_LABELS[err.status];
    if (err.status >= 500) return "Erreur du serveur. Réessayez plus tard.";
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return "Une erreur inattendue est survenue.";
}
