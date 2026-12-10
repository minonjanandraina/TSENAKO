// Base de l'API. En dev, Vite proxyfie "/api" → backend Django (voir vite.config.ts).
export const API_BASE = import.meta.env.VITE_API_BASE ?? "/api/v1";
