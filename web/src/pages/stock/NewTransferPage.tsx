import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { ErrorBanner } from "@/components/ErrorBanner";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import { products, storages } from "@/lib/resources";
import { type Transfer, transfers } from "@/lib/stock";
import { useToast } from "@/lib/toast";

import { ProductCatalog } from "./ProductCatalog";
import { parseQty, useStockMap } from "./stockInput";

interface Line {
  productId: number;
  name: string;
  quantity: number;
}

/** Préparation d'un transfert entre dépôts (RG-S10), sur le modèle de l'écran de vente :
 *  catalogue à gauche (stock disponible au dépôt source), lignes à droite. Enregistre un
 *  transfert `PREPARATION` (ou, via `/transfers/:id/edit`, en remplace les lignes), ou le crée et
 *  l'envoie d'un coup. Le stock ne bouge qu'à l'envoi (sortie source) puis à la réception. */
export function NewTransferPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const { id } = useParams();
  const editId = id ? Number(id) : null;
  const existing = useQuery({
    queryKey: ["transfers", editId],
    queryFn: () => transfers.get(editId as number),
    enabled: editId !== null,
  });

  const storageList = useList(storages, { page: 1 });
  const productList = useList(products, { page: 1 });
  const [sourceId, setSource] = useState<number | "">("");
  const [destinationId, setDestination] = useState<number | "">("");
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [prefilled, setPrefilled] = useState(false);
  const sourceStock = useStockMap(sourceId);
  const destinationStock = useStockMap(destinationId);
  const productName = (pid: number, fallback: string) =>
    productList.data?.results.find((p) => p.id === pid)?.name ?? (fallback || `#${pid}`);

  // Mode modification : pré-remplir une seule fois depuis le transfert du serveur.
  useEffect(() => {
    const t = existing.data;
    if (!t || prefilled) return;
    setSource(t.sourceStorage);
    setDestination(t.destinationStorage);
    setNote(t.note ?? "");
    setLines(t.lines.map((l) => ({ productId: l.product, name: "", quantity: l.quantitySent })));
    setPrefilled(true);
  }, [existing.data, prefilled]);

  const save = useMutation({
    mutationFn: async (andSend: boolean): Promise<{ transfer: Transfer; sendError?: unknown }> => {
      const body = {
        lines: lines.map((l) => ({ productId: l.productId, quantity: l.quantity })),
        note: note.trim() || undefined,
      };
      const saved =
        editId === null
          ? await transfers.create({
              ...body,
              sourceStorageId: Number(sourceId),
              destinationStorageId: Number(destinationId),
            })
          : await transfers.update(editId, { ...body, note: note.trim() });
      if (!andSend) return { transfer: saved };
      // Le transfert existe déjà : un échec d'envoi ne doit pas faire perdre la préparation.
      try {
        return { transfer: await transfers.send(saved.id) };
      } catch (sendError) {
        return { transfer: saved, sendError };
      }
    },
    onSuccess: ({ transfer, sendError }, andSend) => {
      void qc.invalidateQueries({ queryKey: ["transfers"] });
      if (andSend && !sendError) {
        void qc.invalidateQueries({ queryKey: ["stocks"] });
        void qc.invalidateQueries({ queryKey: ["stock-report"] });
      }
      if (sendError)
        toast.error(`Transfert enregistré, mais non envoyé : ${errorMessage(sendError)}`);
      else toast.success(andSend ? "Transfert envoyé." : "Transfert enregistré (en préparation).");
      navigate(`/transfers/${transfer.id}`);
    },
  });

  function addProduct(productId: number, name: string) {
    setLines((ls) =>
      ls.some((l) => l.productId === productId)
        ? ls.map((l) => (l.productId === productId ? { ...l, quantity: l.quantity + 1 } : l))
        : [...ls, { productId, name, quantity: 1 }],
    );
  }

  const availableOf = (pid: number) => sourceStock.map.get(pid) ?? 0;

  function submit(andSend: boolean) {
    if (!sourceId || !destinationId)
      return toast.error("Dépôts source et destination obligatoires.");
    if (sourceId === destinationId)
      return toast.error("Les deux dépôts doivent être différents (RG-S4).");
    if (lines.length === 0) return toast.error("Ajoutez au moins un produit.");
    if (lines.some((l) => l.quantity <= 0)) return toast.error("Quantités strictement positives.");
    // En préparation on peut dépasser (le stock peut arriver d'ici l'envoi) ; pas à l'envoi.
    if (andSend && lines.some((l) => l.quantity > availableOf(l.productId)))
      return toast.error("Quantité supérieure au stock du dépôt source (stock négatif interdit).");
    save.mutate(andSend);
  }

  if (editId !== null) {
    if (existing.error) return <ErrorBanner error={existing.error} />;
    if (!existing.data) return <p>Chargement…</p>;
    if (existing.data.status !== "PREPARATION") {
      return (
        <section>
          <p className="muted">Ce transfert n'est plus modifiable (déjà envoyé ou annulé).</p>
          <button className="btn-secondary" onClick={() => navigate(`/transfers/${editId}`)}>
            ← Retour au détail
          </button>
        </section>
      );
    }
  }

  const storageOptions = (storageList.data?.results ?? []).map((s) => (
    <option key={s.id} value={s.id}>
      {s.code} — {s.name}
    </option>
  ));

  return (
    <section className="pos">
      <div className="page-header">
        <h1>{editId === null ? "Nouveau transfert" : `Modifier le transfert #${editId}`}</h1>
        <button
          className="btn-secondary"
          onClick={() => navigate(editId === null ? "/transfers" : `/transfers/${editId}`)}
        >
          {editId === null ? "← Transferts" : "← Détail"}
        </button>
      </div>

      <ErrorBanner error={save.error} />

      <div className="pos-grid">
        <ProductCatalog
          onPick={addProduct}
          selected={(pid) => lines.some((l) => l.productId === pid)}
          hint={sourceId ? (pid) => <>dispo : {availableOf(pid)}</> : undefined}
        />

        <div className="pos-cart">
          <h2>Transfert</h2>
          <div className="pos-options">
            <label className="field">
              <span className="field-label">
                Dépôt source (expédie)<span className="req"> *</span>
              </span>
              <select
                value={sourceId}
                disabled={editId !== null}
                onChange={(e) => setSource(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {storageOptions}
              </select>
            </label>
            <label className="field">
              <span className="field-label">
                Dépôt destination (reçoit)<span className="req"> *</span>
              </span>
              <select
                value={destinationId}
                disabled={editId !== null}
                onChange={(e) => setDestination(e.target.value ? Number(e.target.value) : "")}
              >
                <option value="">—</option>
                {storageOptions}
              </select>
            </label>
          </div>

          {lines.length === 0 && (
            <p className="muted">Cliquez sur un produit du catalogue pour l'ajouter.</p>
          )}
          {lines.map((l) => {
            const name = productName(l.productId, l.name);
            const over = sourceId !== "" && l.quantity > availableOf(l.productId);
            return (
              <div key={l.productId} className="cart-line doc-line">
                <div className="cart-line-name">
                  {name}
                  <div className="field-help">
                    Source : {sourceId ? availableOf(l.productId) : "—"} · Destination :{" "}
                    {destinationId ? (destinationStock.map.get(l.productId) ?? 0) : "—"}
                  </div>
                </div>
                <label className="cart-field">
                  Qté
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={`Quantité — ${name}`}
                    className={over ? "input-warn" : undefined}
                    value={l.quantity}
                    onChange={(e) =>
                      setLines((ls) =>
                        ls.map((x) =>
                          x.productId === l.productId
                            ? { ...x, quantity: parseQty(e.target.value) }
                            : x,
                        ),
                      )
                    }
                  />
                </label>
                <button
                  className="btn-link btn-danger"
                  aria-label={`Retirer ${name}`}
                  onClick={() => setLines((ls) => ls.filter((x) => x.productId !== l.productId))}
                >
                  ×
                </button>
              </div>
            );
          })}

          <label className="field transfer-note">
            <span className="field-label">Note</span>
            <input
              type="text"
              value={note}
              placeholder="ex. réassort boutique"
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          <p className="field-help">
            Le stock sort du dépôt source à l'envoi (au CMUP) et entre à destination à la réception.
          </p>

          <button
            className="pos-submit"
            onClick={() => submit(true)}
            disabled={save.isPending || lines.length === 0}
          >
            {save.isPending
              ? "Enregistrement…"
              : editId === null
                ? "Créer et envoyer"
                : "Enregistrer et envoyer"}
          </button>
          <button
            className="btn-secondary pos-submit-alt"
            onClick={() => submit(false)}
            disabled={save.isPending || lines.length === 0}
          >
            Enregistrer en préparation
          </button>
        </div>
      </div>
    </section>
  );
}
