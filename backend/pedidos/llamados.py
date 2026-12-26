"""
Llamado al mesero desde la mesa (SPEC-027, sección 4).

El cliente toca «Llamar al mesero» o «Pedir la cuenta» en el menú abierto por
el QR de su mesa. Si la mesa ya tiene un pedido abierto, el llamado va al
mesero que lo tomó (es quien conoce la mesa), siempre que siga trabajando;
si no, a cualquiera del personal con el permiso `servicio.llamados`.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from nucleo.permisos import TienePermiso, tiene_permiso

from . import push
from .models import Llamado, Mesa, Pedido, SuscripcionPush

# Un llamado por mesa cada tanto: sin esto un niño con el teléfono hace
# sonar todos los teléfonos del salón cada segundo.
ESPERA_ENTRE_LLAMADOS = timedelta(seconds=20)

PERMISO = "servicio.llamados"


def pedido_abierto(mesa):
    """
    El pedido vigente de la mesa: no anulado y de una cuenta que no se ha
    cobrado (SPEC-013: la visita es la cuenta abierta). Un pedido viejo sin
    cuenta (anterior a SPEC-013) cuenta como abierto mientras no se entregue.
    El más reciente, si hay varios: es el mesero que la atendió último.
    """
    from ventas.models import Cuenta

    return (
        Pedido.objects.filter(mesa=mesa)
        .exclude(estado=Pedido.ANULADO)
        .filter(
            Q(cuenta__estado=Cuenta.ABIERTA)
            | Q(cuenta__isnull=True, estado__in=[
                Pedido.PENDIENTE, Pedido.EN_PREPARACION, Pedido.LISTO,
            ])
        )
        .select_related("mesero")
        .order_by("-creado")
        .first()
    )


def destino_para(mesa):
    """
    Regla de destino: `(pedido, destinatario)`. El destinatario es el mesero
    del pedido abierto **solo si tiene turno abierto**: si ya se fue a su
    casa, el llamado no puede quedarse esperándolo (decisión del autor,
    2026-12-10), pasa a cualquiera (`None`).
    """
    from ventas.operaciones import turnos_abiertos

    pedido = pedido_abierto(mesa)
    if pedido is None:
        return None, None
    mesero = pedido.mesero
    if mesero.is_active and turnos_abiertos().filter(responsable=mesero).exists():
        return pedido, mesero
    return pedido, None


def destinatarios_push(llamado):
    """
    A quién se le manda el aviso al teléfono: al destinatario, o a todos los
    suscritos que puedan atender llamados si el llamado es para cualquiera.
    """
    if llamado.destinatario_id:
        return [llamado.destinatario_id]
    usuarios = {
        s.usuario for s in SuscripcionPush.objects.select_related("usuario")
        .filter(usuario__is_active=True)
    }
    return [u.id for u in usuarios if tiene_permiso(u, PERMISO)]


def _nombre(usuario):
    if usuario is None:
        return None
    return usuario.get_full_name() or usuario.username


def _publico(llamado):
    """Lo que ve el cliente: sin nombres del personal, solo en qué va."""
    if llamado is None:
        return None
    return {
        "id": llamado.id,
        "motivo": llamado.motivo,
        "estado": llamado.estado,
        "creado": llamado.creado,
        "atendido_en": llamado.atendido_en,
        # «Avisamos a tu mesero» vs. «Avisamos al personal».
        "a_tu_mesero": llamado.destinatario_id is not None,
    }


def serializar_para_salon(llamado):
    """La forma corta que va dentro de cada mesa del salón."""
    return {
        "id": llamado.id,
        "motivo": llamado.motivo,
        "creado": llamado.creado,
        "destinatario_nombre": _nombre(llamado.destinatario),
    }


def _para_personal(llamado, usuario):
    mesa = llamado.mesa
    return {
        "id": llamado.id,
        "mesa_codigo": mesa.codigo,
        "mesa_nombre": mesa.nombre,
        "zona_nombre": mesa.zona.nombre,
        "motivo": llamado.motivo,
        "estado": llamado.estado,
        "creado": llamado.creado,
        "destinatario_id": llamado.destinatario_id,
        "destinatario_nombre": _nombre(llamado.destinatario),
        "para_mi": llamado.destinatario_id == usuario.id,
    }


def _avisar(llamado):
    texto = "Pide la cuenta" if llamado.motivo == Llamado.CUENTA else "Llama al mesero"
    push.enviar_en_segundo_plano(destinatarios_push(llamado), {
        "titulo": f"{llamado.mesa.nombre} · {llamado.mesa.zona.nombre}",
        "cuerpo": texto,
        "url": "/mesero/salon",
        # Misma etiqueta por mesa: un segundo aviso reemplaza al primero en
        # la bandeja del teléfono en vez de amontonarse.
        "etiqueta": f"llamado-{llamado.mesa.codigo}",
    })


class LlamarMeseroView(APIView):
    """
    POST /api/mesas/<codigo>/llamar/ `{"motivo": "atencion" | "cuenta"}` —
    público, como el resto de lo que hace el cliente desde el QR.

    Idempotente: si la mesa ya tiene un llamado pendiente, devuelve ese (200)
    en vez de crear otro; el cliente que toca dos veces no avisa dos veces.
    Uno nuevo antes de 20 s del anterior → 429.
    """

    permission_classes = [AllowAny]

    def post(self, request, codigo):
        motivo = request.data.get("motivo") or Llamado.ATENCION
        if motivo not in dict(Llamado.MOTIVOS):
            return Response({"detalle": "Motivo inválido."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # Bloquear la fila de la mesa serializa dos toques simultáneos:
            # el segundo espera y encuentra el llamado del primero.
            mesa = (
                Mesa.objects.select_for_update().select_related("zona")
                .filter(codigo=codigo, activa=True).first()
            )
            if mesa is None:
                return Response({"detalle": "Esa mesa no existe."}, status=status.HTTP_404_NOT_FOUND)

            pendiente = mesa.llamados.filter(estado=Llamado.PENDIENTE).first()
            if pendiente:
                return Response(_publico(pendiente), status=status.HTTP_200_OK)

            ultimo = mesa.llamados.order_by("-creado").first()
            if ultimo and timezone.now() - ultimo.creado < ESPERA_ENTRE_LLAMADOS:
                espera = ESPERA_ENTRE_LLAMADOS - (timezone.now() - ultimo.creado)
                segundos = max(1, int(espera.total_seconds()) + 1)
                return Response(
                    {"detalle": "Acabamos de avisar. Espera un momento.", "reintentar_en": segundos},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(segundos)},
                )

            pedido, destinatario = destino_para(mesa)
            llamado = Llamado.objects.create(
                mesa=mesa, pedido=pedido, motivo=motivo, destinatario=destinatario,
            )
            _avisar(llamado)

        return Response(_publico(llamado), status=status.HTTP_201_CREATED)


class EstadoLlamadoView(APIView):
    """
    GET /api/mesas/<codigo>/llamado/ — público. El último llamado de la mesa,
    para que el cliente vea «Avisamos a tu mesero» → «Ya viene». `null` si
    nunca llamó.
    """

    permission_classes = [AllowAny]

    def get(self, request, codigo):
        mesa = Mesa.objects.filter(codigo=codigo, activa=True).first()
        if mesa is None:
            return Response({"detalle": "Esa mesa no existe."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"llamado": _publico(mesa.llamados.order_by("-creado").first())})


class LlamadosPendientesView(APIView):
    """
    GET /api/llamados/ — los pendientes dirigidos a mí o a cualquiera, del
    más viejo al más nuevo (el que más lleva esperando, primero). Lo sondea
    la app del mesero cada 3 s, como las notificaciones.
    """

    permission_classes = [TienePermiso(PERMISO)]

    def get(self, request):
        llamados = (
            Llamado.objects.filter(estado=Llamado.PENDIENTE)
            .filter(Q(destinatario=request.user) | Q(destinatario__isnull=True))
            .select_related("mesa__zona", "destinatario")
            .order_by("creado")
        )
        return Response([_para_personal(ll, request.user) for ll in llamados])


class AtenderLlamadoView(APIView):
    """
    POST /api/llamados/<id>/atender/ — «Ya voy». Lo puede atender cualquiera
    con el permiso, aunque fuera para otro: el mesero manda (SPEC-012). Si dos
    lo tocan a la vez, el segundo recibe 409 y sabe que alguien ya fue.
    """

    permission_classes = [TienePermiso(PERMISO)]

    def post(self, request, pk):
        with transaction.atomic():
            llamado = (
                Llamado.objects.select_for_update()
                .filter(pk=pk).first()
            )
            if llamado is None:
                return Response({"detalle": "Ese llamado no existe."}, status=404)
            if llamado.estado != Llamado.PENDIENTE:
                return Response({"detalle": "Ese llamado ya fue atendido."}, status=409)
            llamado.estado = Llamado.ATENDIDO
            llamado.atendido_por = request.user
            llamado.atendido_en = timezone.now()
            llamado.save(update_fields=["estado", "atendido_por", "atendido_en"])
        llamado = Llamado.objects.select_related("mesa__zona", "destinatario").get(pk=pk)
        return Response(_para_personal(llamado, request.user))
