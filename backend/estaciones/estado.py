"""El estado de un pedido, a partir del de sus comandas (SPEC-005 y SPEC-028)."""

from pedidos.models import Pedido

from .models import Comanda
from .papel import con_papel


def recalcular_estado_pedido(pedido):
    """
    El estado del pedido se DERIVA del de sus comandas — nunca se elige a
    mano, salvo "entregado" (acción del mesero) y "anulado".

    Una comanda que ya salió en papel, en una estación sin pantalla, no
    espera un «Listo» que nadie va a tocar (SPEC-028): el pedido queda listo
    cuando lo estén las que sí están en pantalla. Si TODO va en papel, el
    pedido queda «en preparación», que es lo que se sabe de cierto y ya deja
    entregarlo; decir «listo» sería inventarlo.
    """
    if pedido.estado in (Pedido.ENTREGADO, Pedido.ANULADO):
        return

    comandas = list(con_papel(pedido.comandas.all()))
    if not comandas:
        return

    en_pantalla = [c.estado for c in comandas if not c.solo_en_papel]
    if en_pantalla and all(e == Comanda.LISTA for e in en_pantalla):
        nuevo = Pedido.LISTO
    elif len(en_pantalla) < len(comandas) or any(
        e in (Comanda.EN_PREPARACION, Comanda.LISTA) for e in en_pantalla
    ):
        nuevo = Pedido.EN_PREPARACION
    else:
        nuevo = Pedido.PENDIENTE

    if nuevo != pedido.estado:
        pedido.estado = nuevo
        pedido.save(update_fields=["estado"])
