import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { can, usePrivileges, useSession } from "@/auth/session";
import { CrudForm, type FieldSpec, type FormValues } from "@/components/CrudForm";
import { DataTable } from "@/components/DataTable";
import { ErrorBanner } from "@/components/ErrorBanner";
import { Modal } from "@/components/Modal";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { ResourceManager } from "@/components/ResourceManager";
import { api } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import {
  type PriceInput,
  type Product,
  type ProductParameters,
  UNITS,
  productParameters,
  productPrices,
  products,
  productTypes,
  today,
} from "@/lib/resources";
import { useToast } from "@/lib/toast";

const UNIT_LABEL: Record<string, string> = Object.fromEntries(UNITS.map((u) => [u.value, u.label]));

/** Champs de prix (RG-P7/P9) : tous obligatoires sauf le prix de gros. */
const PRICE_FIELDS: FieldSpec[] = [
  {
    name: "retailSalesAmount",
    label: "Prix de vente détail (Ar)",
    type: "money",
    required: true,
    group: "Tarifs de vente",
  },
  {
    name: "retailPriceMax",
    label: "Prix détail maximum (Ar)",
    type: "money",
    required: true,
    group: "Tarifs de vente",
    help: "Plafond du prix détail (≥ prix détail).",
  },
  {
    name: "initPrice",
    label: "Prix d'achat de référence (Ar)",
    type: "quantity",
    required: true,
    group: "Achat",
    help: "Peut être fractionnaire (ex. 10 000 Ar pour 12 pièces).",
  },
  {
    name: "wholesalePrice",
    label: "Prix de gros (Ar)",
    type: "money",
    group: "Tarifs de vente",
    help: "Facultatif : sans prix de gros, le produit ne se vend pas en gros (RG-P7).",
  },
];

/** Contrôle d'écran des prix (le serveur tranche, RG-P9). Renvoie un message ou `null`. */
function priceProblem(v: FormValues): string | null {
  const retail = Number(v.retailSalesAmount ?? 0);
  const max = Number(v.retailPriceMax ?? 0);
  if (retail <= 0 || max <= 0 || Number(v.initPrice ?? 0) <= 0)
    return "Les prix doivent être strictement positifs.";
  if (retail > max) return "Le prix détail ne peut pas dépasser le prix détail maximum.";
  if (v.wholesalePrice !== undefined && Number(v.wholesalePrice) <= 0)
    return "Le prix de gros doit être strictement positif (ou laissé vide).";
  return null;
}

function toPrice(v: FormValues): PriceInput {
  return {
    initPrice: Number(v.initPrice),
    retailSalesAmount: Number(v.retailSalesAmount),
    retailPriceMax: Number(v.retailPriceMax),
    wholesalePrice: v.wholesalePrice === undefined ? null : Number(v.wholesalePrice),
  };
}

/** Version en vigueur aujourd'hui (RG-P6), à partir de la liste des versions. */
function currentOf(rows: ProductParameters[], productId: number): ProductParameters | undefined {
  const day = today();
  return rows
    .filter(
      (p) =>
        p.product === productId &&
        p.isActive &&
        (!p.dateValidFrom || p.dateValidFrom <= day) &&
        (!p.dateValidTo || p.dateValidTo >= day),
    )
    .sort((a, b) => (b.dateValidFrom ?? "").localeCompare(a.dateValidFrom ?? "") || b.id - a.id)[0];
}

/** Produits (`/products`) : création avec prix obligatoires (+ photo si exigée), prix
 *  versionnés avec historique (`/products/{id}/prices`), photo (`/media/product/{uuid}`). */
export function ProductsPage() {
  const typeList = useList(productTypes, { page: 1 });
  const priceList = useList(productParameters, { page: 1 });
  const photoRequired = useSession((s) => s.context?.settings?.REQUIRE_PRODUCT_PHOTO) === "1";
  const typeOptions = (typeList.data?.results ?? []).map((t) => ({
    value: t.id,
    label: `${t.code ? t.code + " — " : ""}${t.name ?? ""}`,
  }));
  const typeLabel = (id: number) => typeOptions.find((o) => o.value === id)?.label ?? String(id);

  const [creating, setCreating] = useState(false);
  const [priceFor, setPriceFor] = useState<Product | null>(null);
  const [photoFor, setPhotoFor] = useState<Product | null>(null);

  const productFields: FieldSpec[] = [
    { name: "code", label: "Code", type: "text", required: true, group: "Identification" },
    { name: "name", label: "Nom", type: "text", required: true, group: "Identification" },
    {
      name: "productType",
      label: "Catégorie",
      type: "select",
      required: true,
      options: typeOptions,
      group: "Classement",
    },
    {
      name: "unit",
      label: "Unité",
      type: "select",
      required: true,
      options: UNITS,
      group: "Classement",
    },
    {
      name: "barcode",
      label: "Code-barres",
      type: "text",
      group: "Identification",
      help: "Unique dans la société ; un doublon est refusé (409).",
    },
    {
      name: "minStock",
      label: "Seuil d'alerte (stock bas)",
      type: "quantity",
      group: "Stock",
      help: "Laisser vide pour désactiver l'alerte.",
    },
  ];

  return (
    <>
      <ResourceManager<Product, Record<string, unknown>>
        title="Produits"
        newLabel="Nouveau produit"
        resource={products}
        writePrivilege="catalog.manage"
        searchText={(r) => `${r.name} ${r.code} ${r.barcode ?? ""}`}
        onCreate={() => setCreating(true)}
        modalSize="wide"
        columns={[
          { key: "code", header: "Code" },
          { key: "name", header: "Nom" },
          { key: "unit", header: "Unité", render: (r) => UNIT_LABEL[r.unit] ?? r.unit },
          { key: "productType", header: "Catégorie", render: (r) => typeLabel(r.productType) },
          {
            key: "retail",
            header: "Prix détail",
            align: "right",
            render: (r) => {
              const cur = currentOf(priceList.data?.results ?? [], r.id);
              return cur?.retailSalesAmount != null ? (
                <MoneyDisplay amount={cur.retailSalesAmount} />
              ) : (
                <span className="field-error">aucun prix</span>
              );
            },
          },
          {
            key: "minStock",
            header: "Seuil",
            align: "right",
            render: (r) => (r.minStock != null ? r.minStock : "—"),
          },
          {
            key: "photo",
            header: "Photo",
            render: (r) =>
              r.photo ? (
                "✓"
              ) : photoRequired ? (
                <span className="badge badge-low">manquante</span>
              ) : (
                "—"
              ),
          },
        ]}
        // Édition : fiche produit seulement ; les prix se changent par version (bouton « Prix »).
        fields={productFields}
        toForm={(r) => ({
          code: r.code,
          name: r.name,
          productType: r.productType,
          unit: r.unit,
          barcode: r.barcode ?? "",
          minStock: r.minStock ?? "",
        })}
        toPayload={(v) => ({ ...v, insertDate: today() })}
        rowActions={(row) => (
          <>
            <button className="btn-link" onClick={() => setPriceFor(row)}>
              Prix
            </button>
            <button className="btn-link" onClick={() => setPhotoFor(row)}>
              Photo
            </button>
          </>
        )}
      />

      {creating && (
        <NewProductDialog
          productFields={productFields}
          photoRequired={photoRequired}
          onClose={() => setCreating(false)}
          onPhotoFailed={(p) => setPhotoFor(p)}
        />
      )}
      {priceFor && <PriceDialog product={priceFor} onClose={() => setPriceFor(null)} />}
      {photoFor && <PhotoDialog product={photoFor} onClose={() => setPhotoFor(null)} />}
    </>
  );
}

/** Création d'un produit **avec son prix** (RG-P9) et, si `REQUIRE_PRODUCT_PHOTO = 1`, sa photo
 *  (RG-P8). Le produit et son prix sont créés ensemble par le serveur (tout ou rien) ; la photo
 *  est envoyée juste après, nommée d'après l'`uuid` du produit. */
function NewProductDialog({
  productFields,
  photoRequired,
  onClose,
  onPhotoFailed,
}: {
  productFields: FieldSpec[];
  photoRequired: boolean;
  onClose: () => void;
  onPhotoFailed: (p: Product) => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [photo, setPhoto] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: async (v: FormValues) => {
      const { retailSalesAmount, retailPriceMax, initPrice, wholesalePrice, ...fields } = v;
      const product = await products.create({
        ...fields,
        insertDate: today(),
        prices: toPrice({ retailSalesAmount, retailPriceMax, initPrice, wholesalePrice }),
      });
      if (!photo) return { product, photoError: null };
      try {
        await api.upload(`/media/product/${product.uuid}`, "file", photo);
        return { product, photoError: null };
      } catch (photoError) {
        return { product, photoError };
      }
    },
    onSuccess: ({ product, photoError }) => {
      void qc.invalidateQueries({ queryKey: [products.path] });
      void qc.invalidateQueries({ queryKey: [productParameters.path] });
      onClose();
      if (photoError) {
        // Le produit existe déjà : on rouvre l'envoi de photo plutôt que de perdre la saisie.
        toast.error(`Produit créé, mais photo non enregistrée : ${errorMessage(photoError)}`);
        onPhotoFailed(product);
      } else {
        toast.success("Produit créé avec son prix.");
      }
    },
  });

  function submit(v: FormValues) {
    const p = priceProblem(v);
    if (p) return setProblem(p);
    if (photoRequired && !photo) return setProblem("Photo obligatoire (paramètre de la société).");
    setProblem(null);
    create.mutate(v);
  }

  return (
    <Modal title="Nouveau produit" open onClose={onClose} size="wide">
      <ErrorBanner error={create.error} />
      {problem && <p className="field-error">{problem}</p>}
      <CrudForm
        fields={[...productFields, ...PRICE_FIELDS]}
        initial={{ unit: "PIECE" }}
        submitting={create.isPending}
        submitLabel="Créer le produit"
        onSubmit={submit}
        onCancel={onClose}
      >
        <fieldset className="form-section">
          <legend>Photo</legend>
          <label className="field">
            <span className="field-label">
              Photo du produit{photoRequired && <span className="req"> *</span>}
            </span>
            <input
              type="file"
              accept="image/*"
              aria-label="Photo du produit"
              onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
            />
            <span className="field-help">
              {photoRequired
                ? "Obligatoire : paramètre « photo produit obligatoire » activé."
                : "Facultative."}
            </span>
          </label>
        </fieldset>
      </CrudForm>
    </Modal>
  );
}

/** Statut d'une version de prix, pour lire l'historique d'un coup d'œil. */
function versionStatus(p: ProductParameters, currentId: number | null): string {
  if (p.id === currentId) return "En vigueur";
  if (!p.isActive) return "Remplacé";
  if (p.dateValidFrom && p.dateValidFrom > today()) return "Programmé";
  return "Clôturé";
}

/** Prix d'un produit : version en vigueur, historique, et changement de prix (nouvelle version
 *  datée qui clôt la précédente, RG-P6). Un prix n'est jamais réécrit. */
function PriceDialog({ product, onClose }: { product: Product; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const canWrite = can(usePrivileges(), "catalog.manage");
  const [changing, setChanging] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const history = useQuery({
    queryKey: ["product-prices", product.id],
    queryFn: () => productPrices.history(product.id),
  });
  const rows = history.data?.results ?? [];
  const current = rows.find((r) => r.id === history.data?.current);

  const change = useMutation({
    mutationFn: (v: FormValues) =>
      productPrices.change(product.id, {
        ...toPrice(v),
        effectiveDate: v.effectiveDate ? String(v.effectiveDate) : undefined,
      }),
    onSuccess: (data) => {
      qc.setQueryData(["product-prices", product.id], data);
      void qc.invalidateQueries({ queryKey: [productParameters.path] });
      setChanging(false);
      toast.success("Nouveau prix enregistré (l'ancien est conservé dans l'historique).");
    },
  });

  function submit(v: FormValues) {
    const p = priceProblem(v);
    if (p) return setProblem(p);
    if (v.effectiveDate && String(v.effectiveDate) < today())
      return setProblem("La date d'effet ne peut pas être passée.");
    setProblem(null);
    change.mutate(v);
  }

  return (
    <Modal title={`Prix — ${product.name}`} open onClose={onClose} size="wide">
      {history.error && <ErrorBanner error={history.error} />}
      {changing ? (
        <>
          <ErrorBanner error={change.error} />
          {problem && <p className="field-error">{problem}</p>}
          <CrudForm
            fields={[
              ...PRICE_FIELDS,
              {
                name: "effectiveDate",
                label: "Date d'effet",
                type: "date",
                group: "Application",
                help: "Aujourd'hui par défaut ; une date future programme le changement.",
              },
            ]}
            initial={{
              retailSalesAmount: current?.retailSalesAmount ?? undefined,
              retailPriceMax: current?.retailPriceMax,
              initPrice: current?.initPrice ?? undefined,
              wholesalePrice: current?.wholesalePrice ?? undefined,
              effectiveDate: today(),
            }}
            submitting={change.isPending}
            submitLabel="Enregistrer le nouveau prix"
            onSubmit={submit}
            onCancel={() => setChanging(false)}
          />
        </>
      ) : (
        <>
          <div className="page-header">
            <span className="muted">
              {current ? (
                <>
                  En vigueur : détail <MoneyDisplay amount={current.retailSalesAmount ?? 0} />
                  {current.wholesalePrice != null && (
                    <>
                      {" "}
                      · gros <MoneyDisplay amount={current.wholesalePrice} />
                    </>
                  )}
                </>
              ) : (
                "Aucun prix en vigueur : le produit ne peut pas être vendu."
              )}
            </span>
            {canWrite && <button onClick={() => setChanging(true)}>Modifier le prix</button>}
          </div>
          <h3 className="section-title">Historique des prix</h3>
          <DataTable<ProductParameters>
            rows={rows}
            isLoading={history.isLoading}
            emptyLabel="Aucun prix enregistré."
            columns={[
              {
                key: "status",
                header: "Statut",
                render: (r) => {
                  const s = versionStatus(r, history.data?.current ?? null);
                  return (
                    <span className={s === "En vigueur" ? "badge badge-open" : "badge"}>{s}</span>
                  );
                },
              },
              { key: "dateValidFrom", header: "Du", render: (r) => r.dateValidFrom ?? "—" },
              { key: "dateValidTo", header: "Au", render: (r) => r.dateValidTo ?? "—" },
              {
                key: "retailSalesAmount",
                header: "Détail",
                align: "right",
                render: (r) =>
                  r.retailSalesAmount != null ? <MoneyDisplay amount={r.retailSalesAmount} /> : "—",
              },
              {
                key: "retailPriceMax",
                header: "Détail max",
                align: "right",
                render: (r) => <MoneyDisplay amount={r.retailPriceMax} />,
              },
              {
                key: "wholesalePrice",
                header: "Gros",
                align: "right",
                render: (r) =>
                  r.wholesalePrice != null ? <MoneyDisplay amount={r.wholesalePrice} /> : "—",
              },
              {
                key: "initPrice",
                header: "Achat réf.",
                align: "right",
                render: (r) =>
                  r.initPrice != null ? <MoneyDisplay amount={Math.round(r.initPrice)} /> : "—",
              },
              { key: "insertDate", header: "Saisi le", render: (r) => r.insertDate ?? "—" },
            ]}
          />
        </>
      )}
    </Modal>
  );
}

/** Téléversement de la photo d'un produit (`PUT /media/product/{uuid}`, RG-P8). */
function PhotoDialog({ product, onClose }: { product: Product; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  async function upload() {
    if (!file) return;
    setBusy(true);
    try {
      await api.upload(`/media/product/${product.uuid}`, "file", file);
      void qc.invalidateQueries({ queryKey: [products.path] });
      toast.success("Photo enregistrée.");
      onClose();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={`Photo — ${product.name}`} open onClose={onClose} size="wide">
      <div className="crud-form">
        <label className="field">
          <span className="field-label">Image du produit</span>
          <input
            type="file"
            accept="image/*"
            aria-label="Image du produit"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <span className="field-help">Remplace la photo existante le cas échéant.</span>
        </label>
        <div className="form-actions">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>
            Annuler
          </button>
          <button type="button" onClick={upload} disabled={!file || busy}>
            {busy ? "Envoi…" : "Téléverser"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
