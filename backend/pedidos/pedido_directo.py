"""
Pedido directo desde la mesa (SPEC-028, sección C).

El cliente manda su pedido a cocina sin que un mesero lea el QR. Solo desde
una mesa que un mesero HABILITÓ: esa persona vio a la gente sentada, y esa es
la garantía que reemplaza a la confirmación de ADR-002. El modo se enciende en
Ajustes y viene apagado; apagado, todo sigue como siempre.

`PedirDirectoView` es pública y crea ventas, así que no confía en NADA de lo
que manda el teléfono: ni el precio, ni que el plato exista, ni que la mesa
siga habilitada, ni que no haya mandado lo mismo hace un segundo. Exige el pase
que da escanear el QR (SPEC-029), y lo que se pide sale del carrito de la mesa,
guardado aquí, y no de lo que mande quien toca el botón.
"""

import hashlib
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from configuracion.helpers import config
from menu.promociones import motivo_no_disponible
from nucleo.permisos import TienePermiso
from ventas.operaciones import cuenta_para

from . import push
from .carrito_mesa import (
    carrito_json,
    comentarios_de,
    platos_para_cocina,
    renglones_de,
    vaciar,
)
from .creacion import bloquear_platos, crear_pedido, no_vendibles
from .llamados import asignar_siguiente
from .mesero_mesa import candidatos, ligar_mesa, mesero_json, puede_responder
from .models import Llamado, Mesa, Notificacion, Pedido
from .visita import (
    NO_EXISTE,
    TERMINADA,
    habilitar_visita,
    pase_de,
)

CLAVE_MODO = "pedido-directo-en-mesa"

SIN_HABILITAR = {
    "detalle": "Llame al mesero para que le habilite el pedido.",
    "codigo": "no_habilitada",
}


def modo_encendido():
    return config(CLAVE_MODO, False) is True


def responsable_del_pedido(mesa):
    """
    A nombre de quién queda un pedido directo: `Pedido.mesero` es obligatorio
    porque toda venta tiene un responsable real (ADR-002).

    1. **El mesero de la mesa**, tenga o no turno. Quien cierra turno suelta
       sus mesas, así que si sigue anotado es porque está ahí; el caso sin
       turno es el administrador que habilitó una mesa sin abrir caja.
    2. Si la mesa quedó suelta (cerró turno el que la habilitó), **el mesero
       en turno al que le toca** según el contador: es quien la va a atender y
       le llega el aviso. Ponerlo a nombre del que se fue le cargaría a su día
       una venta que no atendió y mandaría el aviso a su casa.
    3. **Nadie en turno → `None`, y no se recibe el pedido.** Sin una persona
       que responda no hay garantía. Es además lo que cierra una mesa que
       quedó habilitada por olvido al acabar la noche.
    """
    if mesa.mesero is not None and mesa.mesero.is_active:
        return mesa.mesero
    return next(iter(candidatos()), None)


def puede_pedir(mesa):
    return modo_encendido() and mesa.pedido_habilitado and responsable_del_pedido(mesa) is not None


def _mesa_json(mesa):
    return {
        "codigo": mesa.codigo,
        "nombre": mesa.nombre,
        "mesero": mesero_json(mesa.mesero),
        "pedido_habilitado": mesa.pedido_habilitado,
    }


# --------------------------------------------------------------------------
# El mesero, desde el salón
# --------------------------------------------------------------------------

class HabilitarPedidoView(APIView):
    """
    POST /api/mesas/<codigo>/habilitar-pedido/ `{"habilitado": bool}`.

    Habilitar deja la mesa a cargo de quien lo hace, aunque tuviera otro
    mesero: es quien está parado frente a la mesa y quien va a responder por
    lo que pidan. Y cierra el llamado: si está ahí, ya la atendió.
    """

    permission_classes = [TienePermiso("servicio.pedidos")]

    def post(self, request, codigo):
        habilitado = request.data.get("habilitado")
        if not isinstance(habilitado, bool):
            return Response({"detalle": "Indique si la mesa queda habilitada o no."}, status=400)
        if not modo_encendido():
            return Response(
                {"detalle": "El pedido directo desde la mesa está apagado en Ajustes."}, status=409)

        with transaction.atomic():
            mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
            if mesa is None:
                return Response(NO_EXISTE, status=404)
            # Antes que la marca: si la visita anterior se venció, abrir la
            # nueva apaga el permiso que dejó.
            if habilitado:
                habilitar_visita(mesa)
            mesa.pedido_habilitado = habilitado
            mesa.save(update_fields=["pedido_habilitado"])
            if habilitado:
                ligar_mesa(mesa, request.user, forzar=True)
                mesa.cerrar_llamados(por=request.user)
        return Response(_mesa_json(mesa))


class TomarMesaView(APIView):
    """
    POST /api/mesas/<codigo>/tomar/ — «esta mesa la atiendo yo» (SPEC-028,
    D3): relevos, o la mesa que otro dejó a medias. Lo que ya se pidió sigue a
    nombre de quien lo tomó; cambia quién responde de aquí en adelante.
    """

    permission_classes = [TienePermiso("servicio.pedidos")]

    def post(self, request, codigo):
        with transaction.atomic():
            mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
            if mesa is None:
                return Response(NO_EXISTE, status=404)
            ligar_mesa(mesa, request.user, forzar=True)
            # Si estaba sonando, que deje de sonarle al anterior.
            llamado = (
                Llamado.objects.select_for_update()
                .filter(mesa=mesa, estado=Llamado.PENDIENTE)
                .exclude(destinatario=request.user).first()
            )
            if llamado is not None and puede_responder(request.user):
                llamado.mesa = mesa
                asignar_siguiente(llamado, timezone.now())
        return Response(_mesa_json(mesa))


# --------------------------------------------------------------------------
# El cliente, desde su teléfono
# --------------------------------------------------------------------------

def _estado(mesa, pase, version=None):
    """
    Lo que el menú necesita para saber qué ofrecer: el QR del pedido, «Llame al
    mesero» o el carrito de la mesa.
    """
    habilitado = puede_pedir(mesa)
    return {
        "activo": modo_encendido(),
        "habilitado": habilitado,
        # Cada celular pregunta cada 3 s: si no ha cambiado nada, no se arma.
        "carrito": carrito_json(pase) if habilitado and str(pase.visita.version) != version else None,
    }


class EstadoPedidoDirectoView(APIView):
    """GET /api/mesas/<codigo>/pedido-directo/?version=N — público, con el pase."""

    permission_classes = [AllowAny]

    def get(self, request, codigo):
        mesa = Mesa.objects.select_related("mesero").filter(codigo=codigo, activa=True).first()
        if mesa is None:
            return Response(NO_EXISTE, status=404)
        pase = pase_de(request, mesa)
        if pase is None:
            return Response(TERMINADA, status=403)
        return Response(_estado(mesa, pase, request.query_params.get("version")))


def codigo_directo(mesa, clave):
    """
    El anti-duplicado del pedido directo, en la misma columna única que el del
    QR (`Pedido.codigo_qr`). El prefijo «d-» no puede salir de un QR (que es
    hexadecimal), así que no chocan, y de paso deja saber por cuál puerta entró
    cada pedido. Lleva la mesa: una clave copiada no devuelve el pedido de otra.
    """
    huella = hashlib.sha256(f"{mesa.codigo}:{clave}".encode()).hexdigest()
    return f"d-{huella[:14]}"


def _respuesta(pedido, mesa, pase):
    total = sum(d.precio_congelado * d.cantidad for d in pedido.detalles.all())
    return {
        "pedido": pedido.id, "mesa": mesa.nombre, "total": total,
        # Cómo quedó el de la mesa. `None` si entretanto se acabó la visita.
        "carrito": carrito_json(pase) if pase is not None else None,
    }


def _avisar_que_pidio(pedido, mesa):
    """El aviso queda guardado (si el mesero recarga, sigue ahí) y va al teléfono."""
    nombre = mesa.nombre.strip()
    mensaje = f"{'Mesa ' + nombre if nombre.isdigit() else nombre} ya pidió a cocina"
    Notificacion.objects.create(
        mesero=pedido.mesero, pedido=pedido, tipo=Notificacion.PEDIDO_DIRECTO, mensaje=mensaje,
    )
    push.enviar_en_segundo_plano([pedido.mesero_id], {
        "tipo": "pedido_directo",
        "titulo": mensaje,
        "cuerpo": f"Pedido #{pedido.id}. No tiene que hacer nada: ya está en cocina.",
        "url": "/mesero/pedidos",
        # Una etiqueta por pedido: el segundo de la misma mesa no debe tapar al
        # primero, ni ninguno de los dos a un llamado.
        "etiqueta": f"pedido-{pedido.id}",
        "pedido_id": pedido.id,
        "mesa_codigo": mesa.codigo,
        "mesa_nombre": mesa.nombre,
    })


class PedirDirectoView(APIView):
    """
    POST /api/mesas/<codigo>/pedir/ `{clave: uuid, version}` — «Enviar a
    cocina» lo de toda la mesa. Público, con el pase.

    La `clave` la genera el teléfono una vez por envío: si se corta la señal y
    reintenta, o toca dos veces, recibe el mismo pedido (200) y a cocina llega
    uno solo. La `version` es la del carrito que la persona vio al confirmar:
    si alguien lo cambió entretanto, no se envía algo que nadie aprobó.
    """

    permission_classes = [AllowAny]

    def post(self, request, codigo):
        datos = request.data if isinstance(request.data, dict) else {}
        try:
            clave = UUID(str(datos.get("clave")))
        except ValueError:
            return Response({"detalle": "Falta la clave del pedido."}, status=400)

        with transaction.atomic():
            # Con la mesa bloqueada, el resto pasa de a uno: el doble toque
            # encuentra el pedido del primero, dos celulares de la misma mesa
            # no envían dos veces lo mismo, y si caja está cobrando se espera a
            # que termine — y entonces la visita ya se acabó.
            mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
            if mesa is None:
                return Response(NO_EXISTE, status=404)

            # Antes que nada el repetido: su pedido SÍ entró, y debe saberlo
            # aunque un segundo después hayan cerrado la mesa o el plato se
            # haya agotado (quizás con ese mismo pedido).
            codigo_pedido = codigo_directo(mesa, clave)
            repetido = Pedido.objects.filter(codigo_qr=codigo_pedido).first()
            if repetido is not None:
                return Response(_respuesta(repetido, mesa, pase_de(request, mesa)), status=200)

            pase = pase_de(request, mesa)
            if pase is None:
                return Response(TERMINADA, status=403)
            mesero = None
            if modo_encendido() and mesa.pedido_habilitado:
                mesero = responsable_del_pedido(mesa)
            if mesero is None:
                return Response(SIN_HABILITAR, status=403)

            visita = pase.visita
            renglones = list(renglones_de(visita).select_related("pase"))
            if not renglones:
                return Response({
                    "detalle": "El carrito de la mesa está vacío.",
                    "codigo": "vacio", "carrito": carrito_json(pase),
                }, status=409)
            if datos.get("version") != visita.version:
                return Response({
                    "detalle": "Alguien de su mesa cambió el pedido. Revíselo y envíelo de nuevo.",
                    "codigo": "cambio", "carrito": carrito_json(pase),
                }, status=409)

            platos = bloquear_platos(r.plato_id for r in renglones)
            agotados = no_vendibles(platos.values())
            if agotados:
                return Response({
                    "detalle": (
                        motivo_no_disponible(agotados[0]) if len(agotados) == 1
                        else "Algunos platos de su pedido ya no están disponibles."
                    ),
                    "codigo": "agotado",
                    "platos": sorted(p.id for p in agotados),
                }, status=409)

            pedido = crear_pedido(
                mesa=mesa,
                # La cuenta abierta de la mesa, o una nueva: igual que por QR.
                cuenta=cuenta_para(mesa=mesa),
                mesero=mesero,
                nombre_cliente="",
                comentario=comentarios_de(renglones),
                codigo=codigo_pedido,
                items=[
                    {**it, "plato": platos[it["plato_id"]]} for it in platos_para_cocina(renglones)
                ],
            )
            vaciar(visita, pedido, pase, renglones)
            _avisar_que_pidio(pedido, mesa)

            # Releído: lleva lo que se acaba de anotar de este celular.
            respuesta = _respuesta(pedido, mesa, pase_de(request, mesa))
        return Response(respuesta, status=201)
