"""
Pedido directo desde la mesa (SPEC-028, sección C).

El cliente manda su pedido a cocina sin que un mesero lea el QR. Solo desde
una mesa que un mesero HABILITÓ: esa persona vio a la gente sentada, y esa es
la garantía que reemplaza a la confirmación de ADR-002. El modo se enciende en
Ajustes y viene apagado; apagado, todo sigue como siempre.

`PedirDirectoView` es pública y crea ventas, así que no confía en NADA de lo
que manda el teléfono: ni el precio, ni que el plato exista, ni que la mesa
siga habilitada, ni que no haya mandado lo mismo hace un segundo.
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
from .creacion import (
    MAX_COMENTARIO,
    PedidoMalFormado,
    bloquear_platos,
    crear_pedido,
    no_vendibles,
    texto_limpio,
)
from .llamados import asignar_siguiente
from .mesero_mesa import candidatos, ligar_mesa, mesero_json, puede_responder
from .models import Llamado, Mesa, Notificacion, Pedido

CLAVE_MODO = "pedido-directo-en-mesa"

# Topes de un solo envío. No son reglas del negocio: son lo que separa el
# pedido de una mesa grande de alguien jugando con el teléfono. Quien necesite
# más manda otro pedido, que entra a la misma cuenta.
MAX_RENGLONES = 60
MAX_CANTIDAD = 50
MAX_OBSERVACION = 200   # DetallePedido.observacion
MAX_NOMBRE = 80         # Pedido.nombre_cliente
MAX_ID = 2 ** 63 - 1    # más grande que esto, PostgreSQL responde con un error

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


NO_EXISTE = {"detalle": "Esa mesa no existe."}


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

class EstadoPedidoDirectoView(APIView):
    """
    GET /api/mesas/<codigo>/pedido-directo/ — público. `activo`: el
    restaurante usa este modo. `habilitado`: esta mesa ya puede pedir. Con
    eso el menú sabe si al final muestra el QR, «Enviar a cocina» o «Llame al
    mesero para que le habilite el pedido».
    """

    permission_classes = [AllowAny]

    def get(self, request, codigo):
        mesa = Mesa.objects.select_related("mesero").filter(codigo=codigo, activa=True).first()
        if mesa is None:
            return Response(NO_EXISTE, status=404)
        return Response({"activo": modo_encendido(), "habilitado": puede_pedir(mesa)})


def _entero(valor):
    # `True` es un entero para Python: sin excluirlo, `cantidad: true` pediría uno.
    return isinstance(valor, int) and not isinstance(valor, bool)


def _leer_cuerpo(datos):
    """`(clave, nombre_cliente, comentario, renglones)`, todo revisado y con tope."""
    if not isinstance(datos, dict):
        raise PedidoMalFormado("El pedido no se entiende.")
    try:
        clave = UUID(str(datos.get("clave")))
    except ValueError:
        raise PedidoMalFormado("Falta la clave del pedido.")

    items = datos.get("items")
    if not isinstance(items, list) or not items:
        raise PedidoMalFormado("El carrito está vacío.")
    if len(items) > MAX_RENGLONES:
        raise PedidoMalFormado(
            f"Son demasiados platos para un solo envío (máximo {MAX_RENGLONES} renglones).")

    renglones = []
    for it in items:
        if not isinstance(it, dict) or not _entero(it.get("plato")) or not 0 < it["plato"] <= MAX_ID:
            raise PedidoMalFormado("Un plato del carrito no se entiende.")
        cantidad = it.get("cantidad")
        if not _entero(cantidad) or not 1 <= cantidad <= MAX_CANTIDAD:
            raise PedidoMalFormado(f"La cantidad de cada plato va de 1 a {MAX_CANTIDAD}.")
        renglones.append({
            "plato_id": it["plato"],
            "cantidad": cantidad,
            "observacion": texto_limpio(it.get("observacion"), MAX_OBSERVACION, "La observación"),
        })
    nombre = texto_limpio(datos.get("nombre_cliente"), MAX_NOMBRE, "El nombre")
    comentario = texto_limpio(datos.get("comentario"), MAX_COMENTARIO, "El comentario")
    return clave, nombre, comentario, renglones


def codigo_directo(mesa, clave):
    """
    El anti-duplicado del pedido directo, en la misma columna única que el del
    QR (`Pedido.codigo_qr`). El prefijo «d-» no puede salir de un QR (que es
    hexadecimal), así que no chocan, y de paso deja saber por cuál puerta entró
    cada pedido. Lleva la mesa: una clave copiada no devuelve el pedido de otra.
    """
    huella = hashlib.sha256(f"{mesa.codigo}:{clave}".encode()).hexdigest()
    return f"d-{huella[:14]}"


def _respuesta(pedido, mesa):
    total = sum(d.precio_congelado * d.cantidad for d in pedido.detalles.all())
    return {"pedido": pedido.id, "mesa": mesa.nombre, "total": total}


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
    POST /api/mesas/<codigo>/pedir/ — «Enviar a cocina». Público.

    `{clave: uuid, nombre_cliente, comentario?, items: [{plato, cantidad,
    observacion}]}`.
    La `clave` la genera el teléfono una vez por pedido: si se corta la señal
    y reintenta, o toca dos veces, recibe el mismo pedido (200) y a cocina
    llega uno solo.
    """

    permission_classes = [AllowAny]

    def post(self, request, codigo):
        try:
            clave, nombre, comentario, renglones = _leer_cuerpo(request.data)
        except PedidoMalFormado as e:
            return Response({"detalle": str(e)}, status=400)

        with transaction.atomic():
            # Con la mesa bloqueada, el resto pasa de a uno: el doble toque
            # encuentra el pedido del primero, dos celulares de la misma mesa
            # no abren dos cuentas, y si caja está cobrando se espera a que
            # termine — y entonces la mesa ya no está habilitada.
            mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
            if mesa is None:
                return Response(NO_EXISTE, status=404)

            # Antes que nada el repetido: su pedido SÍ entró, y debe saberlo
            # aunque un segundo después hayan cerrado la mesa o el plato se
            # haya agotado (quizás con ese mismo pedido).
            codigo_pedido = codigo_directo(mesa, clave)
            repetido = Pedido.objects.filter(codigo_qr=codigo_pedido).first()
            if repetido is not None:
                return Response(_respuesta(repetido, mesa), status=200)

            mesero = None
            if modo_encendido() and mesa.pedido_habilitado:
                mesero = responsable_del_pedido(mesa)
            if mesero is None:
                return Response(SIN_HABILITAR, status=403)

            platos = bloquear_platos(r["plato_id"] for r in renglones)
            # Un plato borrado de la carta se responde igual que un agotado:
            # para el cliente es lo mismo, y con el id su carrito lo quita.
            faltan = {r["plato_id"] for r in renglones} - set(platos)
            agotados = no_vendibles(platos.values())
            if faltan or agotados:
                detalle = (
                    motivo_no_disponible(agotados[0]) if len(agotados) == 1 and not faltan
                    else "Algunos platos de su pedido ya no están disponibles."
                )
                return Response({
                    "detalle": detalle,
                    "codigo": "agotado",
                    "platos": sorted(faltan | {p.id for p in agotados}),
                }, status=409)

            pedido = crear_pedido(
                mesa=mesa,
                # La cuenta abierta de la mesa, o una nueva: igual que por QR.
                cuenta=cuenta_para(mesa=mesa),
                mesero=mesero,
                nombre_cliente=nombre,
                comentario=comentario,
                codigo=codigo_pedido,
                items=[
                    {**r, "plato": platos[r["plato_id"]]} for r in renglones
                ],
            )
            _avisar_que_pidio(pedido, mesa)

        return Response(_respuesta(pedido, mesa), status=201)
