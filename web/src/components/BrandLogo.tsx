import { APP_NAME } from "@/lib/brand";

/**
 * Logo de la plateforme (fichiers de `public/`). `full` = icône + nom (pages publiques),
 * `icon` = cintre et panier seuls (barre latérale, petits formats).
 */
export function BrandLogo({
  variant = "full",
  className,
}: {
  variant?: "full" | "icon";
  className?: string;
}) {
  return (
    <img
      src={variant === "full" ? "/logo.png" : "/logo-icon.png"}
      alt={APP_NAME}
      className={className ?? (variant === "full" ? "brand-logo" : "brand-icon")}
      draggable={false}
    />
  );
}
