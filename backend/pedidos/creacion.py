"""
Crear un pedido (SPEC-002, SPEC-028).

Hay dos puertas para que un pedido entre a cocina: el mesero que confirma el
QR del cliente y la mesa habilitada que pide directo. Lo que cambia entre las
dos es QUIÉN responde y cómo se evita el duplicado; lo que pasa después —
congelar precios, abrir o sumar a la cuenta, repartir a las estaciones, ocupar
la mesa — es exactamente lo mismo y por eso está una sola vez, aquí. Dos
copias terminarían cobrando distinto según por dónde se pidió.

Todo lo de este módulo se llama DENTRO de la transacción de quien lo usa y,
si hay mesa, con su fila ya bloqueada (ADR-008).
"""

from estaciones.ruteo import rutear_pedido
from menu.models import Plato
from menu.promociones import desglose_para_congelar, se_puede_vender

from .mesero_mesa import ligar_mesa
from .models import DetallePedido, Mesa, Pedido


# Tope de `Pedido.comentario`.
MAX_COMENTARIO = 200


class PedidoMalFormado(Exception):
    """Lo que mandó el cliente no se puede leer; el mensaje es para mostrárselo."""


def texto_limpio(valor, tope, que):
    """
    Un texto escrito por el cliente, revisado. Lo que se pasa del tope se
    rechaza y no se recorta: la mitad de «sin maní, soy alérgico» dice otra cosa.
    """
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise PedidoMalFormado(f"{que} no es un texto.")
    # PostgreSQL no guarda el carácter nulo: sin quitarlo la petición se cae.
    valor = valor.replace("\x00", "").strip()
    if len(valor) > tope:
        raise PedidoMalFormado(f"{que} no puede pasar de {tope} letras.")
    return valor


def bloquear_platos(ids):
    """
    Relee los platos con su fila bloqueada: `{id: plato}`.

    SPEC-017: la disponibilidad y el precio son los de ESTE momento, no los de
    cuando el cliente armó el carrito. En orden de id, para que dos pedidos
    con los mismos platos no se bloqueen entre sí.
    """
    return {
        plato.id: plato
        # `of=("self",)`: el orden del plato cruza con su categoría, nula en
        # una promoción (SPEC-023); se bloquea solo el plato.
        for plato in Plato.objects.select_for_update(of=("self",)).filter(
            id__in=sorted(set(ids)),
        ).order_by("id")
    }


def no_vendibles(platos):
    """
    Los que no se pueden vender ahora: agotados, o promociones que vencieron
    mientras el cliente decidía (SPEC-023).
    """
    return [p for p in platos if not se_puede_vender(p)]


def crear_pedido(*, mesa, cuenta, mesero, nombre_cliente, codigo, items,
                 es_domicilio=False, comentario=""):
    """
    Escribe el pedido y lo manda a las estaciones.

    `items`: `[{"plato": Plato, "cantidad": int, "observacion": str}]` con los
    platos que devolvió `bloquear_platos`. El precio sale de ahí, nunca de lo
    que mandó el teléfono del cliente.

    `comentario` es el del pedido entero («es un cumpleaños», «soy alérgico
    al maní»): hasta el 2026-12-26 el cliente lo escribía y se perdía.

    `codigo` es el anti-duplicado (`Pedido.codigo_qr`, único en la base).
    """
    pedido = Pedido.objects.create(
        mesa=mesa,
        es_domicilio=es_domicilio,
        cuenta=cuenta,
        mesero=mesero,
        nombre_cliente=nombre_cliente,
        codigo_qr=codigo,
        comentario=comentario,
    )
    for it in items:
        DetallePedido.objects.create(
            pedido=pedido,
            plato=it["plato"],
            nombre_congelado=it["plato"].nombre,
            precio_congelado=it["plato"].precio,
            desglose_congelado=desglose_para_congelar(it["plato"]),
            cantidad=it["cantidad"],
            observacion=it["observacion"],
        )

    # Distribuye el pedido en comandas por estación (SPEC-005). Dentro de la
    # misma transacción: si el ruteo falla (p.ej. no hay ninguna estación
    # configurada), el pedido no queda a medias.
    rutear_pedido(pedido)

    # Que entre un pedido es el ÚNICO evento que ocupa una mesa (SPEC-012). Ni
    # escanear el QR de la mesa ni generar el del pedido la cambian: hasta que
    # no hay pedido, la mesa sigue como esté.
    if mesa is not None:
        mesa.cambiar_estado(Mesa.OCUPADA)
        # Quien le tomó el pedido queda a cargo de la mesa (SPEC-028, D1).
        ligar_mesa(mesa, mesero)

    return pedido
