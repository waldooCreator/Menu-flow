"""
Llamado al mesero desde la mesa (SPEC-027, sección 4; SPEC-028, sección B).

El cliente toca «Llamar al mesero» o «Pedir la cuenta» en el menú abierto por
el QR de su mesa. Le suena a UNA persona: al mesero de la mesa si está en
turno; si la mesa no tiene, al que menos pedidos lleve hoy. El cliente no
escoge a quién.

Si no responde, el aviso se repite cada 30 segundos y a los 2 minutos pasa al
siguiente. No hay tareas de fondo que lo hagan: se revisa cada vez que alguien
consulta (`revisar_llamados`), y siempre hay alguien consultando mientras
importa — el teléfono del cliente que espera y las apps de los meseros.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from nucleo.permisos import TienePermiso

from . import push
from .mesero_mesa import (
    PERMISO_LLAMADOS as PERMISO,
    candidatos,
    es_de_caja,
    ligar_mesa,
    nombre_de,
    pedido_abierto,
    puede_responder,
    responsable_de,
    usuarios_de_caja,
)
from .models import AsignacionLlamado, Llamado, Mesa
from .visita import TERMINADA, pase_de

# Un llamado por mesa cada tanto: sin esto un niño con el teléfono hace
# sonar todos los teléfonos del salón cada segundo.
ESPERA_ENTRE_LLAMADOS = timedelta(seconds=20)

# Un aviso push suena una vez y ya; repetirlo es lo más parecido a insistir.
REPETIR_AVISO = timedelta(seconds=30)
# Cuánto se espera a uno antes de pasarle el llamado al siguiente.
PASAR_AL_SIGUIENTE = timedelta(seconds=120)
# «Voy en camino» no puede dejar al cliente sin botón para siempre: si nadie
# llegó en este tiempo, volver a llamar abre un llamado nuevo.
VENCE_EN_CAMINO = timedelta(minutes=3)


# --------------------------------------------------------------------------
# A quién le suena
# --------------------------------------------------------------------------

def destinatarios_push(llamado):
    """
    A quién se le manda el aviso al teléfono: al destinatario, o a caja si ya
    no queda mesero a quién pasárselo. Antes de SPEC-028 «sin destinatario»
    era para todo el personal, y lo que es de todos no es de nadie.
    """
    if llamado.destinatario_id:
        return [llamado.destinatario_id]
    return list(usuarios_de_caja().values_list("id", flat=True))


def texto_aviso(mesa):
    """
    «Te solicitan en la Mesa 7». Con el nombre real de la mesa: si se llama
    «Barra 3» o «VIP» no se le antepone «la Mesa», que sería otro sitio.
    """
    nombre = mesa.nombre.strip()
    if nombre.isdigit():
        return f"Te solicitan en la Mesa {nombre}"
    articulo = "la " if nombre.lower().startswith("mesa") else ""
    return f"Te solicitan en {articulo}{nombre}"


def _avisar(llamado, usuario_ids=None):
    mesa = llamado.mesa
    motivo = "Pide la cuenta" if llamado.motivo == Llamado.CUENTA else "Llama al mesero"
    push.enviar_en_segundo_plano(
        destinatarios_push(llamado) if usuario_ids is None else usuario_ids,
        {
            # Distingue el llamado (urgente) de «ya pidió a cocina» (SPEC-028).
            "tipo": "llamado",
            "titulo": texto_aviso(mesa),
            "cuerpo": f"{motivo} · {mesa.zona.nombre}",
            "url": "/mesero/salon",
            # Misma etiqueta por mesa: un segundo aviso reemplaza al primero en
            # la bandeja del teléfono en vez de amontonarse.
            "etiqueta": f"llamado-{mesa.codigo}",
            "llamado_id": llamado.id,
            "mesa_codigo": mesa.codigo,
            "mesa_nombre": mesa.nombre,
            "motivo": llamado.motivo,
        },
    )


def _asignar(llamado, mesero, ahora):
    """Se lo pasa a `mesero`, arranca sus dos relojes y le avisa."""
    llamado.destinatario = mesero
    llamado.asignado_en = llamado.avisado_en = ahora
    llamado.save(update_fields=["destinatario", "asignado_en", "avisado_en"])
    AsignacionLlamado.objects.get_or_create(
        llamado=llamado, mesero=mesero, defaults={"creada": ahora},
    )
    _avisar(llamado)


def _pasar_a_caja(llamado, ahora):
    """Nadie más a quién pasárselo: queda sin destinatario y responde caja."""
    llamado.destinatario = None
    llamado.asignado_en = llamado.avisado_en = ahora
    llamado.a_caja_en = llamado.a_caja_en or ahora
    llamado.save(update_fields=["destinatario", "asignado_en", "avisado_en", "a_caja_en"])
    _avisar(llamado)


def asignar_siguiente(llamado, ahora):
    """
    Al mesero propio de la mesa; si no tiene, al que le toque de los que aún
    no han recibido ESTE llamado; y si ya lo recibieron todos (o no hay nadie
    en turno), a caja.
    """
    propio = responsable_de(llamado.mesa)
    if propio is not None:
        return _asignar(llamado, propio, ahora)
    ya_avisados = set(llamado.asignaciones.values_list("mesero_id", flat=True))
    siguiente = next((c for c in candidatos() if c.id not in ya_avisados), None)
    if siguiente is not None:
        return _asignar(llamado, siguiente, ahora)
    return _pasar_a_caja(llamado, ahora)


# --------------------------------------------------------------------------
# Escalado (B6)
# --------------------------------------------------------------------------

def _revisar_uno(llamado, ahora):
    """
    Qué toca hacer con un llamado pendiente. La fila ya está bloqueada y
    recién leída: si otro sondeo se adelantó, los relojes ya están corridos y
    aquí no se cumple ninguna condición.
    """
    # Un llamado sin relojes es anterior a SPEC-028: cuenta desde que se creó.
    toca_repetir = ahora - (llamado.avisado_en or llamado.creado) >= REPETIR_AVISO
    se_demoro = ahora - (llamado.asignado_en or llamado.creado) >= PASAR_AL_SIGUIENTE

    propio = responsable_de(llamado.mesa)
    if propio is not None:
        if llamado.destinatario_id != propio.id:
            # La mesa cambió de manos mientras sonaba.
            return _asignar(llamado, propio, ahora)
        # Mesa con mesero propio: el autor pidió «solo» el suyo, así que no
        # pasa a otro. Se avisa ADEMÁS a caja, una vez, para que alguien lo
        # busque.
        if se_demoro and llamado.a_caja_en is None:
            llamado.a_caja_en = ahora
            llamado.save(update_fields=["a_caja_en"])
            _avisar(llamado, usuarios_de_caja().exclude(pk=propio.pk).values_list("id", flat=True))
    elif llamado.destinatario_id is None:
        if llamado.a_caja_en is None:
            # Ni mesero ni caja: es anterior a SPEC-028, o borraron al usuario.
            return asignar_siguiente(llamado, ahora)
    elif se_demoro or not puede_responder(llamado.destinatario):
        # No contestó, o cerró su turno: no tiene sentido seguir esperándolo.
        return asignar_siguiente(llamado, ahora)

    if toca_repetir:
        llamado.avisado_en = ahora
        llamado.save(update_fields=["avisado_en"])
        _avisar(llamado)


def revisar_llamados(mesa=None):
    """
    Repite o pasa los llamados que ya esperaron demasiado: los de una mesa, o
    todos.

    La consulta llega de muchos teléfonos a la vez. Primero se mira SIN
    bloquear cuáles están vencidos (casi siempre ninguno) y solo esos se
    bloquean. `skip_locked`: si otro sondeo ya lo está revisando no se espera
    turno para repetir el trabajo, se sigue de largo.
    """
    ahora = timezone.now()
    corte = ahora - REPETIR_AVISO
    vencidos = Llamado.objects.filter(estado=Llamado.PENDIENTE, mesa__activa=True).filter(
        Q(avisado_en__lte=corte)
        | Q(asignado_en__lte=ahora - PASAR_AL_SIGUIENTE, a_caja_en__isnull=True)
        | Q(avisado_en__isnull=True)
    )
    if mesa is not None:
        vencidos = vencidos.filter(mesa=mesa)

    for pk, mesa_id in list(vencidos.order_by("creado").values_list("pk", "mesa_id")):
        with transaction.atomic():
            # Siempre la mesa y después el llamado, como en todo este módulo:
            # el mismo orden en todas partes es lo que evita los abrazos
            # mortales (ADR-008).
            suya = Mesa.objects.select_for_update(skip_locked=True).filter(pk=mesa_id).first()
            if suya is None:
                continue
            llamado = Llamado.objects.select_for_update().filter(
                pk=pk, estado=Llamado.PENDIENTE,
            ).first()
            if llamado is None:
                continue
            llamado.mesa = suya
            # La hora se toma YA con el bloqueo: con la de antes de esperar, un
            # sondeo lento repetiría lo que otro acaba de hacer.
            _revisar_uno(llamado, timezone.now())


# --------------------------------------------------------------------------
# Cómo se ve
# --------------------------------------------------------------------------

def _publico(llamado):
    """Lo que ve el cliente: sin nombres del personal, solo en qué va."""
    if llamado is None:
        return None
    return {
        "id": llamado.id,
        "motivo": llamado.motivo,
        "estado": llamado.estado,
        "creado": llamado.creado,
        "en_camino_en": llamado.en_camino_en,
        "atendido_en": llamado.atendido_en,
        # «Avisamos a tu mesero» vs. «Avisamos al personal».
        "a_tu_mesero": llamado.destinatario_id is not None,
    }


def serializar_para_salon(llamado):
    """La forma corta que va dentro de cada mesa del salón."""
    return {
        "id": llamado.id,
        "motivo": llamado.motivo,
        "estado": llamado.estado,
        "creado": llamado.creado,
        "destinatario_nombre": nombre_de(llamado.destinatario),
    }


def _para_personal(llamado, usuario, de_caja=None):
    mesa = llamado.mesa
    if de_caja is None:
        de_caja = es_de_caja(usuario)
    return {
        "id": llamado.id,
        "mesa_codigo": mesa.codigo,
        "mesa_nombre": mesa.nombre,
        "zona_nombre": mesa.zona.nombre,
        "mensaje": texto_aviso(mesa),
        "motivo": llamado.motivo,
        "estado": llamado.estado,
        "creado": llamado.creado,
        "destinatario_id": llamado.destinatario_id,
        "destinatario_nombre": nombre_de(llamado.destinatario),
        # Me está sonando A MÍ: soy el destinatario, o soy caja y ya le tocó a
        # caja. Es lo que decide si la app muestra la alerta grande.
        "para_mi": llamado.destinatario_id == usuario.id or bool(llamado.a_caja_en and de_caja),
        # Lo llevo yo: dije «voy en camino» y falta «ya los atendí».
        "mio": llamado.estado == Llamado.EN_CAMINO and llamado.en_camino_por_id == usuario.id,
    }


# --------------------------------------------------------------------------
# El cliente
# --------------------------------------------------------------------------

class LlamarMeseroView(APIView):
    """
    POST /api/mesas/<codigo>/llamar/ `{"motivo": "atencion" | "cuenta"}` —
    público, como el resto de lo que hace el cliente desde el QR, y con el pase
    de la visita (SPEC-029): el de ayer no puede hacer sonar la mesa de hoy.

    Idempotente: si la mesa ya tiene un llamado vivo (pendiente o en camino),
    devuelve ese (200) en vez de crear otro; el cliente que toca dos veces no
    avisa dos veces. Uno nuevo antes de 20 s del anterior → 429.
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
                Mesa.objects.select_for_update(of=("self",)).select_related("zona")
                .filter(codigo=codigo, activa=True).first()
            )
            if mesa is None:
                return Response({"detalle": "Esa mesa no existe."}, status=status.HTTP_404_NOT_FOUND)
            if pase_de(request, mesa) is None:
                return Response(TERMINADA, status=status.HTTP_403_FORBIDDEN)

            ahora = timezone.now()
            vivo = mesa.llamados.filter(estado__in=Llamado.VIVOS).first()
            if vivo and not (
                vivo.estado == Llamado.EN_CAMINO
                and vivo.en_camino_en and ahora - vivo.en_camino_en >= VENCE_EN_CAMINO
            ):
                return Response(_publico(vivo), status=status.HTTP_200_OK)

            ultimo = mesa.llamados.order_by("-creado").first()
            if ultimo and ahora - ultimo.creado < ESPERA_ENTRE_LLAMADOS:
                espera = ESPERA_ENTRE_LLAMADOS - (ahora - ultimo.creado)
                segundos = max(1, int(espera.total_seconds()) + 1)
                return Response(
                    {"detalle": "Acabamos de avisar. Espere un momento.", "reintentar_en": segundos},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(segundos)},
                )

            if vivo:
                # Dijeron «voy en camino» y siguen esperando: se cierra ese y
                # se vuelve a llamar.
                mesa.cerrar_llamados(por=vivo.en_camino_por)

            llamado = Llamado.objects.create(mesa=mesa, pedido=pedido_abierto(mesa), motivo=motivo)
            asignar_siguiente(llamado, ahora)

        return Response(_publico(llamado), status=status.HTTP_201_CREATED)


class EstadoLlamadoView(APIView):
    """
    GET /api/mesas/<codigo>/llamado/ — público. El último llamado de la mesa,
    para que el cliente vea «Avisamos a tu mesero» → «Ya va en camino».
    `null` si nunca llamó.

    El teléfono que espera pregunta cada 4 s, y esa misma pregunta es la que
    hace avanzar el escalado de su mesa.
    """

    permission_classes = [AllowAny]

    def get(self, request, codigo):
        mesa = Mesa.objects.filter(codigo=codigo, activa=True).first()
        if mesa is None:
            return Response({"detalle": "Esa mesa no existe."}, status=status.HTTP_404_NOT_FOUND)
        revisar_llamados(mesa)
        return Response({"llamado": _publico(mesa.llamados.order_by("-creado").first())})


# --------------------------------------------------------------------------
# El personal
# --------------------------------------------------------------------------

class LlamadosPendientesView(APIView):
    """
    GET /api/llamados/ — los dirigidos a mí, los que no tienen destinatario y
    los que yo llevo en camino, del más viejo al más nuevo (el que más lleva
    esperando, primero). Lo sondea la app del mesero cada 3 s.

    A caja le salen además los que ya se le avisaron, aunque la mesa tenga su
    mesero: el aviso le llegó y tiene que poder ver de qué era.
    """

    permission_classes = [TienePermiso(PERMISO)]

    def get(self, request):
        revisar_llamados()
        yo = request.user
        de_caja = es_de_caja(yo)
        me_toca = Q(destinatario=yo) | Q(destinatario__isnull=True)
        if de_caja:
            me_toca |= Q(a_caja_en__isnull=False)
        llamados = (
            Llamado.objects.filter(mesa__activa=True)
            .filter(
                (Q(estado=Llamado.PENDIENTE) & me_toca)
                | Q(estado=Llamado.EN_CAMINO, en_camino_por=yo)
            )
            .select_related("mesa__zona", "destinatario")
            .order_by("creado")
        )
        return Response([_para_personal(ll, yo, de_caja) for ll in llamados])


class _ResponderLlamado(APIView):
    """
    Base de «voy en camino» y «ya los atendí». Puede responder cualquiera con
    el permiso, aunque le sonara a otro: el mesero manda (SPEC-012). Si dos
    responden a la vez, el segundo recibe 409 y sabe que alguien ya fue.
    """

    permission_classes = [TienePermiso(PERMISO)]

    def responder(self, llamado, mesa, usuario):
        raise NotImplementedError

    def post(self, request, pk):
        with transaction.atomic():
            mesa_id = Llamado.objects.filter(pk=pk).values_list("mesa_id", flat=True).first()
            if mesa_id is None:
                return Response({"detalle": "Ese llamado no existe."}, status=404)
            mesa = Mesa.objects.select_for_update().get(pk=mesa_id)
            llamado = Llamado.objects.select_for_update().get(pk=pk)
            if llamado.estado not in Llamado.VIVOS:
                return Response({"detalle": "Ese llamado ya fue atendido."}, status=409)
            if llamado.estado == Llamado.EN_CAMINO and llamado.en_camino_por_id not in (
                None, request.user.id,
            ):
                return Response(
                    {"detalle": f"{nombre_de(llamado.en_camino_por)} ya va en camino."}, status=409)
            self.responder(llamado, mesa, request.user)
        llamado = Llamado.objects.select_related("mesa__zona", "destinatario").get(pk=pk)
        return Response(_para_personal(llamado, request.user))


class EnCaminoLlamadoView(_ResponderLlamado):
    """
    POST /api/llamados/<id>/en-camino/ — «Voy en camino». El cliente lo ve en
    su teléfono, deja de sonar y, si la mesa no tenía mesero en turno, queda
    a cargo de quien respondió (SPEC-028, D1).
    """

    def responder(self, llamado, mesa, usuario):
        if llamado.estado == Llamado.EN_CAMINO:
            return  # tocó dos veces: ya estaba, y no se corre la hora
        llamado.estado = Llamado.EN_CAMINO
        llamado.en_camino_por = usuario
        llamado.en_camino_en = timezone.now()
        # Pasa a ser suyo aunque le sonara a otro: el salón debe decir quién va.
        llamado.destinatario = usuario
        llamado.save(update_fields=["estado", "en_camino_por", "en_camino_en", "destinatario"])
        AsignacionLlamado.objects.get_or_create(llamado=llamado, mesero=usuario)
        ligar_mesa(mesa, usuario)


class AtenderLlamadoView(_ResponderLlamado):
    """
    POST /api/llamados/<id>/atender/ — «Ya los atendí»: cierra el llamado y
    al cliente se le quita el aviso. Vale también sin haber dicho antes «voy
    en camino»: hay veces que se está al lado de la mesa.
    """

    def responder(self, llamado, mesa, usuario):
        llamado.estado = Llamado.ATENDIDO
        llamado.atendido_por = usuario
        llamado.atendido_en = timezone.now()
        llamado.save(update_fields=["estado", "atendido_por", "atendido_en"])
