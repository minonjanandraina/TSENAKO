"""Endpoints de synchro (§13.12) et d'appareils (§13.2).

Canal d'écriture du mobile : ``POST /sync/push`` uniquement — les documents arrivent déjà
dans leur état final et le serveur rejoue les contrôles (le moteur insère de façon idempotente
par ``uuid``). L'authentification de synchro est minimale (``deviceId`` + en-tête
``X-Device-Key``) ; l'auth utilisateur JWT complète relève du sprint API.
"""
from __future__ import annotations

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import account_of, forbidden_body

OBJ = OpenApiTypes.OBJECT

from places.models import Store

from . import devices as device_service
from . import engine
from .models import Device, SyncLog
from .registry import PULL_ONLY, REGISTRY, SCHEMA_VERSION, TABLE_ORDER


def _device_from_request(request) -> Device | None:
    device_id = request.data.get("deviceId") if request.method == "POST" else request.query_params.get("deviceId")
    key = request.headers.get("X-Device-Key", "")
    return device_service.authenticate(device_id or "", key)


def _unauthorized():
    return Response(
        {"code": "DEVICE_UNAUTHORIZED", "rule": "RG-X8", "message": "appareil non enregistré ou révoqué"},
        status=401,
    )


@extend_schema(responses=OBJ, description="Ordre des tables, famille, version de schéma.")
@api_view(["GET"])
@permission_classes([AllowAny])
def manifest(request):
    """GET /sync/manifest — ordre des tables, famille, version de schéma (RG-X12)."""
    if _device_from_request(request) is None:
        return _unauthorized()
    tables = [{"name": name, "family": REGISTRY[name].family, "push": name not in PULL_ONLY}
              for name in TABLE_ORDER]
    return Response({"schemaVersion": SCHEMA_VERSION, "order": TABLE_ORDER, "tables": tables})


@extend_schema(request=OBJ, responses=OBJ, description="Lot {deviceId, table, rows[], resolution?}.")
@api_view(["POST"])
@permission_classes([AllowAny])
def push(request):
    """POST /sync/push — lot ``{deviceId, table, rows[], resolution?}`` (RG-X9, X12)."""
    device = _device_from_request(request)
    if device is None:
        return _unauthorized()
    table = request.data.get("table")
    rows = request.data.get("rows") or []
    resolution = request.data.get("resolution")
    if table not in REGISTRY:
        return Response(
            {"code": "UNKNOWN_TABLE", "rule": "RG-X12", "message": f"table « {table} » non synchronisée"},
            status=400,
        )
    if table in PULL_ONLY:
        return Response(
            {"code": "READ_ONLY_TABLE", "rule": "RG-X6",
             "message": f"table « {table} » gérée par le serveur : envoi refusé depuis un appareil"},
            status=403,
        )
    company = device.store.company if device.store else None
    started = timezone.now()
    result = engine.push_rows(table, rows, company=company, resolution=resolution)
    failed = len(result["rejected"])
    SyncLog.objects.create(
        uuid=request.data.get("runId"), device_id=device.device_id, direction=SyncLog.Direction.PUSH,
        table_name=table, rows_received=len(rows), rows_failed=failed,
        status="OK" if failed == 0 else "PARTIAL", started_at=started, finished_at=timezone.now(),
    )
    Device.objects.filter(pk=device.pk).update(last_sync_at=timezone.now())
    return Response(result)


@extend_schema(responses=OBJ, description="Pull incrémental ?table=&sinceId=&sinceUpdatedAt=&limit=.")
@api_view(["GET"])
@permission_classes([AllowAny])
def pull(request):
    """GET /sync/pull?table=&sinceId=&sinceUpdatedAt=&limit= (RG-X12)."""
    device = _device_from_request(request)
    if device is None:
        return _unauthorized()
    table = request.query_params.get("table")
    if table not in REGISTRY:
        return Response(
            {"code": "UNKNOWN_TABLE", "rule": "RG-X12", "message": f"table « {table} » non synchronisée"},
            status=400,
        )
    try:
        limit = min(int(request.query_params.get("limit", 200)), 500)
    except ValueError:
        limit = 200
    try:
        since_id = int(request.query_params.get("sinceId", 0))
    except ValueError:
        since_id = 0
    started = timezone.now()
    result = engine.pull_rows(
        table, company=device.store.company if device.store else None, since_id=since_id,
        since_updated_at=request.query_params.get("sinceUpdatedAt"), limit=limit,
    )
    SyncLog.objects.create(
        device_id=device.device_id, direction=SyncLog.Direction.PULL, table_name=table,
        rows_sent=len(result["rows"]), status="OK", started_at=started, finished_at=timezone.now(),
    )
    Device.objects.filter(pk=device.pk).update(last_sync_at=timezone.now())
    return Response(result)


@extend_schema(responses=OBJ, description="Historique des runs de synchro.")
@api_view(["GET"])
@permission_classes([AllowAny])
def logs(request):
    """GET /sync/logs — historique des runs (SyncLog)."""
    device = _device_from_request(request)
    if device is None:
        return _unauthorized()
    rows = [
        {
            "direction": log.direction, "table": log.table_name, "rowsSent": log.rows_sent,
            "rowsReceived": log.rows_received, "rowsFailed": log.rows_failed, "status": log.status,
            "startedAt": log.started_at.isoformat() if log.started_at else None,
        }
        # Un appareil ne voit que son propre historique (jamais celui d'une autre société).
        for log in SyncLog.objects.filter(device_id=device.device_id).order_by("-id")[:100]
    ]
    return Response({"logs": rows})


@extend_schema(responses=OBJ, description="État de synchro par appareil : dernière synchro, derniers runs (PRO/GER).")
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def status(request):
    """GET /sync/status — dernière synchro et activité par appareil (§13.12, backoffice)."""
    acc = account_of(request)
    if acc is None or not acc.can("device.view"):
        return Response(forbidden_body("device.view"), status=403)
    store_ids = set(acc.company.stores.values_list("pk", flat=True))
    rows = []
    for d in Device.objects.filter(store_id__in=store_ids):
        last = SyncLog.objects.filter(device_id=d.device_id).order_by("-id").first()
        rows.append({
            "deviceId": d.device_id, "storeId": d.store_id, "isActive": d.is_active,
            "lastSyncAt": d.last_sync_at.isoformat() if d.last_sync_at else None,
            "lastRun": None if last is None else {
                "direction": last.direction, "table": last.table_name, "status": last.status,
            },
        })
    return Response({"devices": rows})


def _device_row(d: Device) -> dict:
    return {
        "id": d.pk, "deviceId": d.device_id, "storeId": d.store_id,
        "storeName": d.store.name if d.store else None, "isActive": d.is_active,
        "lastSyncAt": d.last_sync_at.isoformat() if d.last_sync_at else None,
        "createdAt": d.created_at.isoformat() if d.created_at else None,
    }


def _privilege_or_403(request, privilege):
    acc = account_of(request)
    if acc is None or not acc.can(privilege):
        return None, Response(forbidden_body(privilege), status=403)
    return acc, None


@extend_schema(request=OBJ, responses=OBJ,
               description="Lister (PRO/GER) / enregistrer (PRO) l'appareil d'un point de vente {deviceId, storeId}.")
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def devices(request):
    """GET / POST /devices — appareils de la société (§13.2, RG-X8).

    L'enregistrement renvoie la **clé d'appareil** (une seule fois) : le téléphone s'en sert
    ensuite pour la synchro. Un seul appareil actif par point de vente.
    """
    if request.method == "GET":
        acc, err = _privilege_or_403(request, "device.view")
        if err:
            return err
        qs = (Device.objects.filter(store__company=acc.company)
              .select_related("store").order_by("-is_active", "device_id"))
        return Response({"devices": [_device_row(d) for d in qs]})

    acc, err = _privilege_or_403(request, "device.manage")
    if err:
        return err
    device_id = (request.data.get("deviceId") or "").strip()
    if not device_id:
        return Response({"code": "BAD_REQUEST", "message": "deviceId obligatoire"}, status=400)
    store_id = request.data.get("storeId")
    store = Store.objects.filter(pk=store_id, company=acc.company).first() if store_id else None
    if store is None:
        return Response({"code": "NOT_FOUND", "rule": "RG-X8",
                         "message": "point de vente obligatoire (et de votre société)"}, status=404)
    other = Device.objects.filter(device_id=device_id).exclude(store__company=acc.company).first()
    if other is not None:
        # Identifiant déjà utilisé par une autre société : on ne révèle rien d'autre.
        return Response({"code": "DEVICE_CONFLICT", "rule": "RG-X8",
                         "message": "identifiant d'appareil déjà utilisé"}, status=409)
    existing = Device.objects.filter(device_id=device_id, is_active=True).select_related("store").first()
    if existing is not None:
        if existing.store_id != store.pk:
            return Response({"code": "DEVICE_CONFLICT", "rule": "RG-X8",
                             "message": "appareil déjà actif sur un autre point de vente : révoquez-le d'abord"},
                            status=409)
        # Renvoi idempotent (§13.1) : même appareil, même point de vente → 200.
        return Response({**_device_row(existing), "key": existing.key})
    try:
        device = device_service.register_device(device_id=device_id, store=store, user=acc.anchor)
    except device_service.DeviceError as exc:
        return Response({"code": "DEVICE_CONFLICT", "rule": "RG-X8", "message": str(exc)}, status=409)
    return Response({**_device_row(device), "key": device.key}, status=201)


@extend_schema(request=OBJ, responses=OBJ, description="Révoquer un appareil (perdu, remplacé) — PRO, RG-X8.")
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def device_revoke(request, pk):
    """POST /devices/{id}/revoke — l'appareil ne peut plus synchroniser ; le point de vente est
    libéré pour un nouvel appareil (RG-X8)."""
    acc, err = _privilege_or_403(request, "device.manage")
    if err:
        return err
    device = Device.objects.filter(pk=pk, store__company=acc.company).select_related("store").first()
    if device is None:
        return Response({"code": "NOT_FOUND", "message": "appareil introuvable"}, status=404)
    device_service.revoke_device(device)
    return Response(_device_row(device))
