"""
Qué dice cada papel (SPEC-028, A). Cada función devuelve `(titulo, bloques)`;
el título es para la lista de «papeles que no salieron».

No imprime ni encola: solo redacta. Los números de dinero salen de donde ya
se calculaban (`ventas`), para que el papel y la pantalla digan lo mismo.
"""

from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from .documento import ALTO, GRANDE, Documento


class PapelInvalido(Exception):
    """Eso no se puede imprimir; el mensaje es para mostrárselo a la persona."""


def _nombre(usuario):
    if usuario is None:
        return ""
    return usuario.get_full_name().strip() or usuario.username


def _hora(momento):
    local = timezone.localtime(momento)
    return f"{local.hour % 12 or 12}:{local:%M} {'a. m.' if local.hour < 12 else 'p. m.'}"


def _fecha(momento):
    return f"{timezone.localtime(momento):%d/%m/%Y} {_hora(momento)}"


def _pesos(monto):
    from ventas.operaciones import pesos

    return pesos(monto or 0)


def _marcar_copia(doc, copia):
    if copia:
        doc.texto("*** COPIA ***", centro=True, negrita=True, tam=ALTO)


# --- Cocina -------------------------------------------------------------------

def _encabezado_cocina(doc, comanda, momento):
    pedido = comanda.pedido
    doc.texto(comanda.estacion.nombre.upper(), centro=True, negrita=True)
    doc.texto(pedido.destino, centro=True, negrita=True, tam=GRANDE)
    if pedido.mesa_id and pedido.mesa.zona_id:
        doc.texto(pedido.mesa.zona.nombre, centro=True)
    doc.fila(f"Pedido #{pedido.id}", _hora(momento), negrita=True)
    if pedido.mesero_id:
        doc.texto(f"Mesero: {_nombre(pedido.mesero)}")
    if pedido.nombre_cliente:
        doc.texto(f"Cliente: {pedido.nombre_cliente}")


def _observacion(doc, texto):
    # Es lo que más se pasa por alto y lo que más cuesta: «sin maní» no puede
    # verse igual que el nombre del plato.
    doc.texto(str(texto or "").upper(), negrita=True, tam=ALTO, prefijo=" >> ")


def comanda(fila, copia=False):
    """
    SOLO los platos de esa estación y sin precios: al cocinero no le sirven y
    ocupan el papel que necesita leer de lejos.
    """
    doc = Documento()
    _marcar_copia(doc, copia)
    _encabezado_cocina(doc, fila, fila.creada)
    doc.raya()
    for d in fila.detalles.order_by("id"):
        doc.texto(d.nombre_congelado, negrita=True, tam=ALTO, prefijo=f"{d.cantidad} x ")
        for parte in d.desglose_congelado or []:
            doc.texto(" ".join(str(x) for x in parte) if isinstance(parte, (list, tuple)) else parte,
                      prefijo="    - ")
        _observacion(doc, d.observacion)
    if fila.pedido.comentario:
        doc.raya()
        _observacion(doc, fila.pedido.comentario)
    return f"{fila.estacion.nombre} · {fila.pedido.destino} · pedido #{fila.pedido_id}", doc.bloques


def cambio(novedad, fila, observacion=""):
    """
    Un cambio sobre un pedido que esa estación ya tiene en papel.

    `observacion` es la del plato agregado: la novedad no la guarda, y en
    papel esta es la única vez que la cocina la va a leer.
    """
    from pedidos.models import Novedad

    quitado = novedad.tipo == Novedad.QUITAR_ITEM
    titulos = {
        Novedad.QUITAR_ITEM: "ANULADO", Novedad.AGREGAR_ITEM: "AGREGAR",
        Novedad.CAMBIO_DESTINO: "CAMBIO DE MESA",
    }
    doc = Documento()
    doc.texto(titulos.get(novedad.tipo, "CAMBIO"), centro=True, negrita=True, tam=GRANDE)
    _encabezado_cocina(doc, fila, novedad.creada)
    doc.raya()
    if quitado:
        doc.texto(novedad.antes, negrita=True, tam=GRANDE)
        doc.texto("NO PREPARAR", negrita=True, tam=ALTO)
    elif novedad.tipo == Novedad.AGREGAR_ITEM:
        doc.texto(novedad.despues, negrita=True, tam=ALTO, prefijo="+ ")
        _observacion(doc, observacion)
    else:
        doc.texto(novedad.descripcion, negrita=True, tam=ALTO)
    que = "Anulado" if quitado else "Cambio"
    return f"{que} · {fila.estacion.nombre} · {fila.pedido.destino} · pedido #{fila.pedido_id}", doc.bloques


def comanda_anulada(fila):
    """Se anuló el pedido entero. En pantalla la tarjeta desaparece; un papel no."""
    doc = Documento()
    doc.texto("ANULADO", centro=True, negrita=True, tam=GRANDE)
    _encabezado_cocina(doc, fila, timezone.now())
    doc.raya()
    doc.texto("NO PREPARAR NADA DE ESTE PEDIDO", negrita=True, tam=ALTO)
    for d in fila.detalles.order_by("id"):
        doc.texto(d.nombre_congelado, prefijo=f"{d.cantidad} x ")
    return f"Anulado · {fila.estacion.nombre} · {fila.pedido.destino} · pedido #{fila.pedido_id}", doc.bloques


# --- Caja ---------------------------------------------------------------------

def _encabezado_negocio(doc, cfg):
    doc.texto(cfg["nombre"], centro=True, negrita=True, tam=ALTO)
    if cfg["nit"]:
        doc.texto(f"NIT {cfg['nit']}", centro=True)
    doc.texto(cfg["direccion"], centro=True)
    doc.texto(cfg["telefono"], centro=True)


def _platos(doc, items):
    for item in items:
        doc.fila(f"{item['cantidad']} x {item['nombre']}", _pesos(item["precio"] * item["cantidad"]))
        doc.texto(item["observacion"], prefijo="    ")


def _totales(doc, datos, etiqueta="TOTAL"):
    doc.raya()
    doc.fila("Subtotal", _pesos(datos["subtotal"]))
    for clave, nombre in (("impuesto", "Impuesto"), ("propina", "Propina voluntaria"), ("envio", "Envío")):
        if datos[clave]:
            doc.fila(nombre, _pesos(datos[clave]))
    doc.fila(etiqueta, _pesos(datos["total"]), negrita=True, tam=GRANDE)


def _items_vivos(cuenta):
    """Los platos de la cuenta sin los pedidos anulados: lo que suma `calcular_totales`."""
    from pedidos.models import DetallePedido, Pedido

    return list(
        DetallePedido.objects.filter(pedido__cuenta=cuenta)
        .exclude(pedido__estado=Pedido.ANULADO).order_by("pedido__creado", "id")
        .values("cantidad", "observacion", nombre=F("nombre_congelado"), precio=F("precio_congelado"))
    )


def cuenta_previa(cuenta, copia=False, propina=None):
    """
    `propina`, en pesos: la que quedó en la pantalla del cajero si la quitó o
    la cambió antes de cobrar. Sin decirla, la de siempre (`calcular_totales`:
    el porcentaje sugerido, o nada si la cuenta va sin propina).
    """
    from ventas.models import Cuenta
    from ventas.operaciones import calcular_totales
    from ventas.tiquetes import configuracion_tiquete

    if cuenta.estado != Cuenta.ABIERTA:
        raise PapelInvalido("Esa cuenta ya no está abierta. Imprima el recibo.")
    items = _items_vivos(cuenta)
    if not items:
        raise PapelInvalido("Esa cuenta todavía no tiene platos.")
    totales = calcular_totales(cuenta)
    if propina is not None:
        totales["total"] += propina - totales["propina"]
        totales["propina"] = propina
    doc = Documento()
    _marcar_copia(doc, copia)
    _encabezado_negocio(doc, configuracion_tiquete())
    doc.espacio()
    doc.texto(cuenta.destino, centro=True, negrita=True, tam=GRANDE)
    doc.texto(_fecha(timezone.now()), centro=True)
    doc.raya()
    _platos(doc, items)
    _totales(doc, totales)
    doc.espacio()
    doc.texto("Esta es su cuenta, todavía no es el recibo de pago.", centro=True)
    return f"Cuenta · {cuenta.destino}", doc.bloques


def recibo(cuenta, copia=False):
    """El mismo tiquete de SPEC-016, con los mismos datos: `datos_tiquete`."""
    from ventas.tiquetes import datos_tiquete

    if cuenta.total_congelado is None:
        raise PapelInvalido("Esa cuenta todavía no se ha cobrado.")
    datos = datos_tiquete(cuenta)
    doc = Documento()
    _marcar_copia(doc, copia)
    _encabezado_negocio(doc, datos["configuracion"])
    doc.espacio()
    doc.fila(datos["numero"] or "Sin número", datos["mesa"] or datos["destino"], negrita=True)
    doc.texto(_fecha(datos["fecha"]))
    if datos["cobrador"]:
        doc.texto(f"Cobró: {datos['cobrador']}")
    if datos["estado"] == "anulada":
        doc.texto("ANULADA", centro=True, negrita=True, tam=GRANDE)
        doc.texto(datos["motivo_anulacion"], centro=True)
    doc.raya()
    _platos(doc, datos["items"])
    _totales(doc, datos)
    if datos["medio_pago"]:
        doc.fila("Pagó con", datos["medio_pago"])
    if datos["recibido_efectivo"] is not None and datos["vuelto_efectivo"] is not None:
        doc.fila("Recibido", _pesos(datos["recibido_efectivo"]))
        doc.fila("Vuelto", _pesos(datos["vuelto_efectivo"]))
    doc.espacio()
    doc.texto(datos["configuracion"]["mensaje"], centro=True)
    return f"Recibo {datos['numero'] or ''} · {datos['destino']}".replace("  ", " "), doc.bloques


def domicilio(pedido, copia=False):
    """Lo que necesita quien lleva el pedido: a quién, a dónde y cuánto."""
    from ventas.models import Cuenta
    from ventas.operaciones import calcular_totales

    if not pedido.es_domicilio or pedido.cuenta is None:
        raise PapelInvalido("Ese pedido no es un domicilio.")
    cuenta = pedido.cuenta
    cliente = cuenta.cliente
    doc = Documento()
    _marcar_copia(doc, copia)
    doc.texto("DOMICILIO", centro=True, negrita=True, tam=GRANDE)
    doc.fila(f"Pedido #{pedido.id}", _fecha(pedido.creado), negrita=True)
    doc.raya()
    doc.texto((cliente and cliente.nombre) or pedido.nombre_cliente or "Sin nombre", negrita=True, tam=ALTO)
    if cliente:
        doc.texto(f"Tel. {cliente.telefono}", negrita=True, tam=ALTO)
        # La que se acaba de usar: confirmar el pedido la deja de última.
        donde = cliente.direcciones.order_by("-ultima_vez").first()
        if donde:
            doc.texto(donde.direccion, negrita=True, tam=ALTO)
            doc.texto(donde.indicaciones)
        doc.texto(cliente.observaciones, prefijo="Nota: ")
    doc.raya()
    _platos(doc, _items_vivos(cuenta))
    # Una cuenta anulada ya no recalcula nada vivo: sus pedidos cayeron con ella.
    _totales(doc, calcular_totales(cuenta))
    if cuenta.estado == Cuenta.CERRADA:
        # Que nadie le cobre dos veces en la puerta.
        medio = f" ({cuenta.medio_pago.nombre})" if cuenta.medio_pago else ""
        doc.texto(f"YA ESTÁ PAGO{medio}", centro=True, negrita=True, tam=ALTO)
    if pedido.comentario:
        _observacion(doc, pedido.comentario)
    return f"Domicilio · pedido #{pedido.id}", doc.bloques


def _diferencia_del_cierre(turno, cuadre):
    """
    Si se cerró el cajón, la diferencia es la del arqueo que quedó en el
    libro. No sirve la de `cuadre_de`: para entonces el retiro del cierre ya
    salió de la caja y esa cuenta lo mostraría como plata que sobra.
    """
    from ventas.models import MovimientoCaja

    if turno.base_dejada is None or turno.cerrado_en is None:
        return cuadre["diferencia"]
    # El arqueo se registra en la misma operación del cierre, un instante antes.
    arqueo = MovimientoCaja.objects.filter(
        concepto=MovimientoCaja.DIFERENCIA_ARQUEO, autor=turno.cerrado_por,
        descripcion__startswith="Diferencia de arqueo",
        creado__range=(turno.cerrado_en - timedelta(seconds=30), turno.cerrado_en),
    ).order_by("-creado").first()
    if arqueo is None:
        return 0
    return arqueo.monto if arqueo.tipo == MovimientoCaja.INGRESO else -arqueo.monto


def cierre_turno(turno, copia=False):
    from ventas.models import Turno
    from ventas.operaciones import cuadre_de
    from ventas.tiquetes import configuracion_tiquete

    if turno.estado != Turno.CERRADO:
        raise PapelInvalido("Ese turno todavía está abierto.")
    cuadre = cuadre_de(turno)
    doc = Documento()
    _marcar_copia(doc, copia)
    doc.texto(configuracion_tiquete()["nombre"], centro=True, negrita=True, tam=ALTO)
    doc.texto("Cierre de turno", centro=True, negrita=True, tam=ALTO)
    doc.espacio()
    doc.texto(f"Turno #{turno.id} de {_nombre(turno.responsable)}", negrita=True)
    doc.fila("Abrió", _fecha(turno.abierto_en))
    doc.fila("Cerró", _fecha(turno.cerrado_en))
    if turno.cerrado_por_id and turno.cerrado_por_id != turno.responsable_id:
        doc.fila("Lo cerró", _nombre(turno.cerrado_por))
    doc.raya()
    doc.fila("Ventas del turno", _pesos(cuadre["ventas"]), negrita=True)
    for caja in cuadre["por_caja"]:
        doc.espacio()
        doc.texto(caja["caja"], negrita=True)
        doc.fila("  Entró", _pesos(caja["ingresos"]))
        doc.fila("  Salió", _pesos(caja["egresos"]))
    doc.raya()
    doc.fila("Efectivo contado", _pesos(turno.efectivo_contado), negrita=True)
    if turno.base_dejada is not None:
        doc.fila("Se dejó de base", _pesos(turno.base_dejada))
        doc.fila("Se retiró", _pesos((turno.efectivo_contado or 0) - turno.base_dejada))
    diferencia = _diferencia_del_cierre(turno, cuadre)
    if diferencia:
        doc.fila("FALTÓ" if diferencia < 0 else "SOBRÓ", _pesos(abs(diferencia)), negrita=True, tam=ALTO)
    elif diferencia == 0:
        doc.texto("El efectivo cuadró", negrita=True, tam=ALTO)
    if turno.observacion_cierre:
        doc.espacio()
        doc.texto(turno.observacion_cierre, prefijo="Nota: ")
    doc.espacio().espacio()
    doc.texto("Firma: ____________________")
    return f"Cierre de turno · {_nombre(turno.responsable)}", doc.bloques


def prueba(impresora):
    """Todo lo que puede salir mal, en un papel: tildes, ancho, tamaños y corte."""
    doc = Documento()
    doc.texto("Prueba de impresión", centro=True, negrita=True, tam=ALTO)
    doc.texto(impresora.nombre, centro=True, negrita=True, tam=GRANDE)
    doc.texto(_fecha(timezone.now()), centro=True)
    doc.raya()
    doc.texto("Tildes: á é í ó ú ü ñ Ñ ¿? ¡!")
    doc.fila("2 x Limonada de coco", _pesos(18000))
    _observacion(doc, "Así se ve una nota")
    doc.raya()
    doc.texto("Si la raya de arriba llega de lado a lado y las tildes se leen bien, quedó lista.",
              centro=True)
    return f"Prueba · {impresora.nombre}", doc.bloques
