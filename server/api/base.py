"""Socle REST backoffice (§13.1) : conventions communes à toutes les routes référentielles.

- **camelCase** : les champs JSON sont en camelCase (noms du MCD), la correspondance est
  portée par le sérialiseur, pas par les colonnes (décision transverse).
- **id ou uuid** : ``/ressource/{id}`` ou ``/ressource/uuid:{uuid}`` (§13.1).
- **Idempotence** : une création qui fournit un ``uuid`` déjà présent renvoie l'existant (200).
- **Concurrence optimiste** : une mise à jour qui envoie ``updatedAt`` périmé est refusée (409).
- **Suppression logique** : ``DELETE`` pose ``isDeleted=1`` (RG-X2) ; les listes l'excluent.
- **Périmètre société** : les données sont filtrées par la société de l'utilisateur (RG-X6),
  et une clé étrangère ne peut viser qu'une ligne de la même société (multi-sociétés).
"""
from __future__ import annotations

import re

from rest_framework import serializers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from accounts import places
from accounts.permissions import account_of, require
from sync import tenancy

_CAMEL_BOUNDARY = re.compile(r"_([a-z0-9])")
_SNAKE_BOUNDARY = re.compile(r"([A-Z])")


def to_camel(name: str) -> str:
    return _CAMEL_BOUNDARY.sub(lambda m: m.group(1).upper(), name)


def to_snake(name: str) -> str:
    return _SNAKE_BOUNDARY.sub(lambda m: "_" + m.group(1).lower(), name)


class CamelCaseModelSerializer(serializers.ModelSerializer):
    """ModelSerializer dont les clés JSON sont en camelCase (§13.1)."""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        return {to_camel(k): v for k, v in data.items()}

    def to_internal_value(self, data):
        snake = {to_snake(k): v for k, v in data.items()}
        return super().to_internal_value(snake)


class ReferentialViewSet(viewsets.ModelViewSet):
    """Base des référentiels (sync complète) : scope société, id/uuid, idempotence, 409, soft-delete.

    ``write_privilege`` : privilège exigé pour écrire (create/update/delete). La lecture est
    ouverte à tout utilisateur connecté de la société. Surcharger ``company_field`` si besoin.
    """

    write_privilege: str = "catalog.manage"
    company_field = "company"      # FK directe injectée à la création (None = aucune)
    company_filter = "company"     # lookup de scope en lecture (ex. « product__company », None = global)
    # Périmètre par lieu (RG-X6) : lookup vers le point de vente / le dépôt (None = sans objet).
    store_scope: str | None = None
    storage_scope: str | None = None
    lookup_value_regex = r"[^/]+"  # autorise « uuid:... » dans l'URL

    # --- périmètre société ---------------------------------------------------
    def _company(self):
        account = account_of(self.request)
        if account is None:
            raise PermissionDenied("aucun compte lié à cet utilisateur")
        return account.company

    def _has_company_fk(self) -> bool:
        return self.company_field is not None and any(
            f.name == self.company_field for f in self.queryset.model._meta.fields
        )

    def get_queryset(self):
        qs = self.queryset
        model = qs.model
        if any(f.name == "is_deleted" for f in model._meta.fields):
            qs = qs.filter(is_deleted=False)
        if self.company_filter:
            qs = qs.filter(**{self.company_filter: self._company()})
        if self.store_scope or self.storage_scope:
            qs = places.scope(qs, account_of(self.request), store=self.store_scope,
                              storage=self.storage_scope)
        return qs

    def get_object(self):
        """Résolution par ``id`` ou ``uuid:{uuid}`` (§13.1)."""
        lookup = self.kwargs[self.lookup_field]
        qs = self.filter_queryset(self.get_queryset())
        obj = (
            qs.filter(uuid=lookup[5:]).first() if str(lookup).startswith("uuid:")
            else qs.filter(pk=lookup).first()
        )
        if obj is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("ressource introuvable")
        self.check_object_permissions(self.request, obj)
        return obj

    def get_serializer(self, *args, **kwargs):
        """Les FK du sérialiseur ne proposent que les lignes de la société (une FK vers une
        autre société répond « objet introuvable », sans révéler son existence)."""
        serializer = super().get_serializer(*args, **kwargs)
        account = account_of(self.request)
        if account is None:
            return serializer
        fields = getattr(serializer, "fields", {})
        for field in fields.values():
            qs = getattr(field, "queryset", None)
            if isinstance(field, serializers.RelatedField) and qs is not None and tenancy.known(qs.model):
                field.queryset = tenancy.scope(qs, account.company)
        return serializer

    # --- droits d'écriture ---------------------------------------------------
    def _check_write(self):
        require(account_of(self.request), self.write_privilege)

    # --- CRUD avec conventions ----------------------------------------------
    def create(self, request, *args, **kwargs):
        self._check_write()
        uuid = request.data.get("uuid")
        if uuid:
            existing = self.queryset.model.objects.filter(uuid=uuid).first()
            owned = (self.queryset.filter(**{self.company_filter: self._company()})
                     if self.company_filter else self.queryset)
            if existing is not None and not owned.filter(pk=existing.pk).exists():
                return Response({"code": "CONFLICT", "message": "uuid déjà utilisé"},
                                status=status.HTTP_409_CONFLICT)
            if existing is not None:  # idempotence (§13.1)
                return Response(self.get_serializer(existing).data, status=status.HTTP_200_OK)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create_scoped(serializer, client_uuid=uuid)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_create_scoped(self, serializer, *, client_uuid=None):
        extra = {}
        if self._has_company_fk():
            extra[self.company_field] = self._company()
        # ``insert_by`` imposé = ancre de l'utilisateur connecté (traçabilité, RG-X4).
        model = self.queryset.model
        if any(f.name == "insert_by" for f in model._meta.fields):
            extra["insert_by"] = account_of(self.request).anchor
        # ``uuid`` est l'identité de sync : fourni par le client (``editable=False``, donc
        # ignoré par le sérialiseur → injecté ici), sinon généré par le modèle (§11).
        if client_uuid:
            extra["uuid"] = client_uuid
        serializer.save(**extra)

    def update(self, request, *args, **kwargs):
        self._check_write()
        instance = self.get_object()
        sent = request.data.get("updatedAt")
        if sent and str(sent) != instance.updated_at.isoformat():  # concurrence (§13.1)
            return Response(
                {"code": "CONFLICT", "message": "updatedAt périmé : relire avant de modifier"},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = self.get_serializer(instance, data=request.data, partial=kwargs.get("partial", False))
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        self._check_write()
        instance = self.get_object()
        if not any(f.name == "is_deleted" for f in instance._meta.fields):
            return Response({"code": "METHOD_NOT_ALLOWED"}, status=405)
        instance.is_deleted = True
        instance.save(update_fields=["is_deleted", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
