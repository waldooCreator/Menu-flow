"""
Avisos Web Push al teléfono del personal (SPEC-027, sección 5).

Web Push y no una app de tienda: el navegador del teléfono recibe el aviso
aunque la pantalla esté apagada, y la app se instala desde el mismo sitio
(PWA). Las llaves VAPID identifican a este servidor ante el servicio de push
del navegador; se generan una vez con `manage.py generar_llaves_push`.

Sin llaves configuradas todo esto no hace nada, sin errores: el sistema sigue
funcionando con el aviso en pantalla (sondeo) como hasta hoy.
"""

import json
import logging
import threading

from django.conf import settings
from django.db import close_old_connections, connection, transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SuscripcionPush

log = logging.getLogger(__name__)

# Lo que se espera a cada servicio de push. Va en un hilo aparte, así que no
# frena la respuesta al cliente; solo evita que un servicio caído deje el
# hilo colgado.
TIEMPO_MAXIMO_S = 5

# Respuestas con las que el servicio de push dice «esta suscripción ya no
# existe» (el usuario desinstaló o revocó el permiso): se borra para no
# volver a intentarlo nunca.
SUSCRIPCION_MUERTA = (404, 410)


def configurado():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def enviar_a_suscripciones(suscripciones, datos):
    """
    Envía `datos` (dict → JSON) a cada suscripción, en este mismo hilo.
    Devuelve el conteo `{enviadas, borradas, fallidas}`. Nunca lanza: un
    aviso que no llega no puede tumbar lo que lo provocó.
    """
    resultado = {"enviadas": 0, "borradas": 0, "fallidas": 0}
    if not configurado():
        return resultado

    # Import tardío: el resto del sistema no depende de que la librería esté.
    from pywebpush import WebPushException, webpush

    cuerpo = json.dumps(datos)
    for s in suscripciones:
        try:
            webpush(
                subscription_info={"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}},
                data=cuerpo,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": settings.VAPID_SUBJECT},
                timeout=TIEMPO_MAXIMO_S,
                ttl=300,  # un llamado de hace más de 5 minutos ya no sirve
                # Sin «high», Android en reposo (Doze) puede retener el aviso
                # minutos: FCM lo trata como prioridad normal.
                headers={"Urgency": "high"},
            )
            resultado["enviadas"] += 1
        except WebPushException as e:
            codigo = getattr(e.response, "status_code", None)
            if codigo in SUSCRIPCION_MUERTA:
                SuscripcionPush.objects.filter(pk=s.pk).delete()
                resultado["borradas"] += 1
            else:
                log.warning("Push fallido (%s) a la suscripción %s: %s", codigo, s.pk, e)
                resultado["fallidas"] += 1
        except Exception:  # red caída, llave mal escrita…
            log.exception("Push fallido a la suscripción %s", s.pk)
            resultado["fallidas"] += 1
    return resultado


def enviar_a_usuarios(usuario_ids, datos):
    suscripciones = list(SuscripcionPush.objects.filter(usuario_id__in=usuario_ids))
    return enviar_a_suscripciones(suscripciones, datos)


def _enviar_en_hilo(usuario_ids, datos):
    try:
        close_old_connections()
        enviar_a_usuarios(usuario_ids, datos)
    finally:
        # El hilo abrió su propia conexión a la base: se cierra para no
        # dejarla colgada hasta que PostgreSQL la corte.
        connection.close()


def enviar_en_segundo_plano(usuario_ids, datos):
    """
    Dispara el envío en un hilo, después del commit (si la transacción se
    deshace, no se avisa de algo que no existe). La respuesta al cliente no
    espera al servicio de push.
    """
    usuario_ids = list(usuario_ids)
    if not configurado() or not usuario_ids:
        return

    def arrancar():
        threading.Thread(target=_enviar_en_hilo, args=(usuario_ids, datos), daemon=True).start()

    transaction.on_commit(arrancar)


# --- API ---------------------------------------------------------------------


class ClavePublicaPushView(APIView):
    """
    GET /api/push/clave-publica/ — la llave que el navegador necesita para
    suscribirse. `activo: false` = el servidor no tiene llaves y la tarjeta
    «Avisos en este teléfono» lo explica en vez de fallar al activar.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            "activo": configurado(),
            "clave_publica": settings.VAPID_PUBLIC_KEY if configurado() else "",
            "suscripciones": SuscripcionPush.objects.filter(usuario=request.user).count(),
        })


class SuscribirPushView(APIView):
    """
    POST /api/push/suscribir/ — recibe tal cual `PushSubscription.toJSON()`
    del navegador: `{endpoint, keys: {p256dh, auth}}`. Si ese navegador ya
    estaba suscrito (aun con otro usuario, p. ej. una tableta compartida), la
    suscripción pasa a quien la activa ahora.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        endpoint = request.data.get("endpoint")
        llaves = request.data.get("keys") or {}
        p256dh, auth = llaves.get("p256dh"), llaves.get("auth")
        if not (isinstance(endpoint, str) and endpoint.startswith("https://") and p256dh and auth):
            return Response(
                {"detalle": "Suscripción incompleta: faltan endpoint o llaves."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _, creada = SuscripcionPush.objects.update_or_create(
            endpoint=endpoint,
            defaults={"usuario": request.user, "p256dh": p256dh, "auth": auth},
        )
        return Response({"suscrito": True}, status=201 if creada else 200)


class DesuscribirPushView(APIView):
    """POST /api/push/desuscribir/ `{endpoint}` — solo las propias."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        borradas, _ = SuscripcionPush.objects.filter(
            usuario=request.user, endpoint=request.data.get("endpoint"),
        ).delete()
        return Response({"suscrito": False, "borradas": borradas})


class ProbarPushView(APIView):
    """
    POST /api/push/probar/ — un aviso de prueba a mis propios aparatos.
    Este sí espera el resultado (con tiempo máximo), porque quien lo toca
    está mirando la pantalla para saber si funcionó.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not configurado():
            return Response(
                {"detalle": "El servidor no tiene llaves de avisos (VAPID) configuradas."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        resultado = enviar_a_usuarios([request.user.id], {
            "titulo": "Avisos activos",
            "cuerpo": "Así le llegarán los llamados de las mesas.",
            "url": "/mesero/salon",
            "etiqueta": "prueba",
        })
        return Response(resultado)
