"""
Pedidos listos: avisarle al mesero que ya puede recoger (SPEC-028, «Pedidos
listos»). La notificación guardada es la de siempre (SPEC-006); aquí se decide
a quién le llega, cuáles siguen esperando en la estación y qué dice el
teléfono.
"""

from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from nucleo.permisos import tiene_permiso

from . import push
from .mesero_mesa import en_turno, pedido_abierto
from .models import Notificacion, Pedido

PERMISO = "servicio.pedidos"
# Más viejo que esto ya no espera en ninguna barra: es un pedido que nadie
# marcó como entregado, y no puede sonar para siempre.
VIGENCIA = timedelta(hours=3)
# Una sola para todos: cada aviso nuevo reemplaza al anterior en el teléfono.
ETIQUETA = "listos"
NOMBRES_EN_TITULO = 3


def quien_recoge(pedido):
    """
    El dueño del pedido. Si ya cerró su turno, quien atiende la mesa ahora:
    avisarle a alguien que se fue deja la comida enfriándose. Sin nadie más,
    queda a nombre del dueño, como siempre.

    No se usa `responsable_de`: exige el permiso de los llamados, y un rol a la
    medida puede llevar pedidos sin atender llamados.
    """
    if en_turno(pedido.mesero) or pedido.mesa is None:
        return pedido.mesero
    relevo = pedido.mesa.mesero
    if relevo is None:
        abierto = pedido_abierto(pedido.mesa)
        relevo = abierto.mesero if abierto else None
    return relevo if en_turno(relevo) and tiene_permiso(relevo, PERMISO) else pedido.mesero


def grupo_de(pedido):
    """
    Con qué se junta en la alerta: lo de una misma mesa es un solo viaje. No
    sirve el nombre, que se puede repetir entre zonas.
    """
    return f"mesa-{pedido.mesa_id}" if pedido.mesa_id and not pedido.es_domicilio else f"pedido-{pedido.id}"


def destino_de(pedido):
    """Cómo se nombra en la alerta: dos domicilios a la vez no pueden verse iguales."""
    if pedido.es_domicilio:
        return f"Domicilio #{pedido.id}"
    if pedido.mesa is None:
        return f"Pedido #{pedido.id}"
    nombre = pedido.mesa.nombre.strip()
    return f"Mesa {nombre}" if nombre.isdigit() else nombre


def por_recoger(notificacion, ahora):
    """
    ¿Eso sigue esperando en la estación? Mira la comanda y no solo la
    notificación: una novedad puede devolverla a cocina (SPEC-011), y mandar al
    mesero por un plato que están rehaciendo es peor que no avisarle.
    """
    comanda = notificacion.comanda
    return (
        notificacion.tipo == Notificacion.COMANDA_LISTA
        and comanda is not None and comanda.estado == comanda.LISTA
        and notificacion.pedido.estado not in (Pedido.ENTREGADO, Pedido.ANULADO)
        and ahora - notificacion.creada < VIGENCIA
    )


def _nombres(pedidos):
    """Uno por grupo; si dos mesas se llaman igual, con su zona."""
    por_grupo = {grupo_de(p): p for p in pedidos}.values()
    veces = Counter(destino_de(p) for p in por_grupo)
    return [
        f"{destino_de(p)} ({p.mesa.zona.nombre})" if veces[destino_de(p)] > 1 else destino_de(p)
        for p in por_grupo
    ]


def _enumerar(nombres, maximo=None):
    if maximo and len(nombres) > maximo:
        return f"{', '.join(nombres[:maximo])} y {len(nombres) - maximo} más"
    if len(nombres) == 1:
        return nombres[0]
    return f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def texto_push(notificaciones):
    nombres = _nombres(n.pedido for n in notificaciones)
    uno = len(nombres) == 1
    return {
        "titulo": ("Pedido listo: " if uno else "Pedidos listos: ")
        + _enumerar(nombres, NOMBRES_EN_TITULO),
        "cuerpo": ("Recójalo en " if uno else "Recójalos en ")
        + _enumerar(list(dict.fromkeys(n.comanda.estacion.nombre for n in notificaciones))),
    }


def _avisar_al_telefono(mesero_id):
    ahora = timezone.now()
    pendientes = [
        n for n in Notificacion.objects.filter(
            mesero_id=mesero_id, leida=False, tipo=Notificacion.COMANDA_LISTA,
            creada__gt=ahora - VIGENCIA,
        ).select_related("pedido__mesa__zona", "comanda__estacion").order_by("creada")
        if por_recoger(n, ahora)
    ]
    if not pendientes:
        return
    push.enviar_en_segundo_plano([mesero_id], {
        "tipo": "listos",
        **texto_push(pendientes),
        "url": "/mesero/pedidos",
        "etiqueta": ETIQUETA,
        # Dos «Listo» casi juntos salen por hilos distintos: con esto el
        # teléfono no cambia el resumen completo por uno que llegó atrasado.
        "marca": max(n.id for n in pendientes),
        # La alerta sale en cualquier pantalla: si la app ya está abierta basta
        # traerla al frente, sin sacar al mesero del pedido que va armando.
        "solo_enfocar": True,
    })


def avisar_comanda_lista(comanda):
    """**Llamar dentro de la transacción** que marcó la comanda como lista."""
    pedido = comanda.pedido
    mesero = quien_recoge(pedido)
    # Si la comanda había vuelto a cocina, el aviso anterior ya no vale: sin
    # cerrarlo sonaría también, y quizá a alguien que ya se fue.
    Notificacion.objects.filter(
        comanda=comanda, tipo=Notificacion.COMANDA_LISTA, leida=False).update(leida=True)
    # `destino` y no `mesa.nombre`: un domicilio no tiene mesa (SPEC-011).
    Notificacion.objects.create(
        mesero=mesero, pedido=pedido, comanda=comanda,
        mensaje=f"{comanda.estacion.nombre} — {pedido.destino} está lista",
    )
    # La lista se arma después del commit: si cocina y bar terminan a la vez,
    # el último en guardar ya ve lo del otro. `robust`: que falle el aviso no
    # puede decirle a cocina que el «Listo» no quedó.
    transaction.on_commit(lambda: _avisar_al_telefono(mesero.id), robust=True)
