"""
El carrito de la mesa (SPEC-029, C): lo que varias personas van agregando desde
sus celulares y una sola envía.

Cada quien manda lo suyo con la cantidad **final** y no con un «+1»: con mala
señal el mismo cambio puede llegar dos veces, y así repetirlo no cambia nada.
Todo pasa con la fila de la mesa bloqueada, la misma que toma «Enviar a
cocina»: un plato entra completo antes o después del envío, nunca a la mitad.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from menu.models import Plato
from menu.promociones import se_puede_vender

from .creacion import MAX_COMENTARIO, PedidoMalFormado, texto_limpio
from .models import Mesa, PaseMesa, Pedido, RenglonCarrito
from .visita import NO_EXISTE, TERMINADA, dar_numero, pase_de

# Topes de una mesa. No son reglas del negocio: son lo que separa el pedido de
# una mesa grande de alguien jugando con el teléfono.
MAX_RENGLONES = 60
MAX_CANTIDAD = 50
MAX_OBSERVACION = 200   # DetallePedido.observacion
MAX_ID = 2 ** 63 - 1    # más grande que esto, PostgreSQL responde con un error

def renglones_de(visita):
    """Los que sí van en el pedido."""
    return RenglonCarrito.objects.filter(pase__visita=visita, quitado_en__isnull=True)


def subir_version(visita):
    visita.version += 1
    visita.save(update_fields=["version"])


def carrito_json(pase):
    visita = pase.visita
    todos = list(
        RenglonCarrito.objects.filter(pase__visita=visita)
        .select_related("plato", "pase", "quitado_por")
    )
    vivos = [r for r in todos if r.quitado_en is None]
    comentan = list(visita.pases.exclude(comentario=""))
    comensales = {
        p.id: p for p in (
            *(r.pase for r in todos), *(r.quitado_por for r in todos), *comentan,
            visita.enviado_por, pase,
        ) if p is not None
    }

    envio = None
    if visita.ultimo_pedido_id:
        envio = {
            "pedido": visita.ultimo_pedido_id,
            "total": sum(
                d.precio_congelado * d.cantidad for d in visita.ultimo_pedido.detalles.all()),
            "comensal": visita.enviado_por_id,
            "en": visita.enviado_en,
            # Lo que iba de este celular: ver `PaseMesa.enviado`.
            "mio": pase.enviado,
        }
    return {
        "version": visita.version,
        "yo": pase.id,
        "comensales": [
            {"id": p.id, "numero": p.numero}
            for p in sorted(comensales.values(), key=lambda p: (p.numero is None, p.numero))
        ],
        "renglones": [
            {
                "id": r.id, "comensal": r.pase_id, "plato": r.plato_id,
                "nombre": r.plato.nombre, "precio": r.plato.precio,
                "disponible": se_puede_vender(r.plato),
                "cantidad": r.cantidad, "observaciones": r.observaciones, "nota": r.nota,
            }
            for r in vivos
        ],
        "comentarios": [
            {"comensal": p.id, "texto": p.comentario} for p in comentan
        ],
        "quitados": [
            {
                "id": r.id, "comensal": r.pase_id, "plato": r.plato_id, "nombre": r.plato.nombre,
                "por": r.quitado_por_id, "en": r.quitado_en,
            }
            for r in todos if r.quitado_en is not None
        ],
        "ultimo_envio": envio,
    }


def _entero(valor):
    # `True` es un entero para Python: sin excluirlo, `cantidad: true` pediría uno.
    return isinstance(valor, int) and not isinstance(valor, bool)


def _leer_renglon(it):
    if not isinstance(it, dict) or not _entero(it.get("plato")) or not 0 < it["plato"] <= MAX_ID:
        raise PedidoMalFormado("Un plato del carrito no se entiende.")
    cantidad = it.get("cantidad")
    if not _entero(cantidad) or not 0 <= cantidad <= MAX_CANTIDAD:
        raise PedidoMalFormado(f"La cantidad de cada plato va de 1 a {MAX_CANTIDAD}.")
    etiquetas = it.get("observaciones") or []
    if not isinstance(etiquetas, list) or len(etiquetas) > 30:
        raise PedidoMalFormado("Las indicaciones no se entienden.")
    etiquetas = [t for t in (texto_limpio(e, MAX_OBSERVACION, "La indicación") for e in etiquetas) if t]
    nota = texto_limpio(it.get("nota"), MAX_OBSERVACION, "La indicación")
    renglon = RenglonCarrito(
        plato_id=it["plato"], cantidad=cantidad, observaciones=etiquetas, nota=nota)
    if len(renglon.observacion) > MAX_OBSERVACION:
        raise PedidoMalFormado(f"Las indicaciones de un plato no pueden pasar de {MAX_OBSERVACION} letras.")
    return renglon


def _leer_cambios(datos):
    """`(renglones, comentario | None)`: lo que no viene, no se toca."""
    if not isinstance(datos, dict):
        raise PedidoMalFormado("El carrito no se entiende.")
    renglones = datos.get("renglones", [])
    if not isinstance(renglones, list) or len(renglones) > MAX_RENGLONES:
        raise PedidoMalFormado("El carrito no se entiende.")
    return (
        # Si un plato viniera dos veces, vale lo último.
        {r.plato_id: r for r in map(_leer_renglon, renglones)},
        texto_limpio(datos["comentario"], MAX_COMENTARIO, "El comentario") if "comentario" in datos else None,
    )


class _CarritoView(APIView):
    """Lo común: mesa bloqueada, pase vigente y mesa habilitada."""

    permission_classes = [AllowAny]

    def cambiar(self, pase, datos):
        """Aplica el cambio. Devuelve si cambió algo."""
        raise NotImplementedError

    def post(self, request, codigo):
        from .pedido_directo import SIN_HABILITAR, puede_pedir

        try:
            with transaction.atomic():
                mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
                if mesa is None:
                    return Response(NO_EXISTE, status=404)
                pase = pase_de(request, mesa)
                if pase is None:
                    return Response(TERMINADA, status=403)
                if not puede_pedir(mesa):
                    return Response(SIN_HABILITAR, status=403)
                if self.cambiar(pase, request.data):
                    subir_version(pase.visita)
        except PedidoMalFormado as e:
            return Response({"detalle": str(e)}, status=400)
        return Response(carrito_json(pase))


class CarritoMesaView(_CarritoView):
    """POST /api/mesas/<codigo>/carrito/ — lo mío: platos y comentario."""

    def cambiar(self, pase, datos):
        nuevos, comentario = _leer_cambios(datos)
        mios = {r.plato_id: r for r in pase.renglones.all()}
        # Un plato que borraron de la carta no se puede guardar; el celular lo
        # sabrá al ver que no quedó en el carrito.
        existen = set(Plato.objects.filter(id__in=nuevos).values_list("id", flat=True))
        cambio = False
        for plato_id, nuevo in nuevos.items():
            viejo = mios.get(plato_id)
            if nuevo.cantidad == 0:
                if viejo is not None:
                    viejo.delete()
                    cambio = True
                continue
            if plato_id not in existen:
                continue
            if viejo is None:
                nuevo.pase = pase
                nuevo.save()
                cambio = True
                continue
            antes = (viejo.cantidad, viejo.observaciones, viejo.nota, viejo.quitado_en)
            viejo.cantidad, viejo.observaciones, viejo.nota = (
                nuevo.cantidad, nuevo.observaciones, nuevo.nota)
            viejo.quitado_por = viejo.quitado_en = None  # lo volvió a pedir su dueño
            if antes != (viejo.cantidad, viejo.observaciones, viejo.nota, None):
                viejo.save()
                cambio = True
        if cambio and renglones_de(pase.visita).count() > MAX_RENGLONES:
            raise PedidoMalFormado(
                f"El pedido de la mesa ya tiene {MAX_RENGLONES} platos distintos. Envíelo y siga en otro.")

        if comentario is not None and comentario != pase.comentario:
            pase.comentario = comentario
            pase.save(update_fields=["comentario"])
            cambio = True
            # Todos juntos tienen que caber en el pedido, aunque alguno todavía
            # no tenga platos: puede agregarlos después.
            if len(unir_comentarios(pase.visita.pases.all())) > Pedido._meta.get_field("comentario").max_length:
                raise PedidoMalFormado("Ya no caben más comentarios. Dígaselo a su mesero.")
        if cambio:
            dar_numero(pase)
        return cambio


class _RenglonView(_CarritoView):
    def renglon(self, pase, datos):
        id_ = datos.get("renglon") if isinstance(datos, dict) else None
        if not _entero(id_) or not 0 < id_ <= MAX_ID:
            raise PedidoMalFormado("Ese plato no se entiende.")
        # Si ya no está (lo quitó otro, o ya se envió) no es un error: el
        # carrito que va de vuelta lo muestra como quedó.
        return RenglonCarrito.objects.filter(pk=id_, pase__visita=pase.visita).first()


class QuitarDelCarritoView(_RenglonView):
    """
    POST /api/mesas/<codigo>/carrito/quitar/ `{renglon}`. Cualquiera de la mesa
    puede quitar lo de otro (decisión del autor); a su dueño le avisa.
    """

    def cambiar(self, pase, datos):
        renglon = self.renglon(pase, datos)
        if renglon is None or renglon.quitado_en is not None:
            return False
        if renglon.pase_id == pase.id:
            renglon.delete()
        else:
            renglon.quitado_por, renglon.quitado_en = pase, timezone.now()
            renglon.save(update_fields=["quitado_por", "quitado_en"])
        return True


class DevolverAlCarritoView(_RenglonView):
    """POST /api/mesas/<codigo>/carrito/devolver/ `{renglon}` — «Deshacer»."""

    def cambiar(self, pase, datos):
        renglon = self.renglon(pase, datos)
        if renglon is None or renglon.quitado_en is None:
            return False
        if renglones_de(pase.visita).count() >= MAX_RENGLONES:
            raise PedidoMalFormado("Ya no caben más platos en este pedido. Envíelo y siga en otro.")
        renglon.quitado_por = renglon.quitado_en = None
        renglon.save(update_fields=["quitado_por", "quitado_en"])
        return True


# --------------------------------------------------------------------------
# Del carrito al pedido
# --------------------------------------------------------------------------

def platos_para_cocina(renglones):
    """
    Lo de todos, sumando lo que es igual: a cocina le sirve «3 limonadas», no
    tres renglones de una. Con otra indicación es otro plato.
    """
    juntos = {}
    for r in renglones:
        clave = (r.plato_id, r.observacion)
        juntos[clave] = juntos.get(clave, 0) + r.cantidad
    return [
        {"plato_id": plato, "observacion": observacion, "cantidad": cantidad}
        for (plato, observacion), cantidad in juntos.items()
    ]


def unir_comentarios(pases):
    return " · ".join(p.comentario for p in pases if p.comentario)


def comentarios_de(renglones):
    """
    Los de quienes piden algo. El de quien se quedó sin platos no va: a cocina
    le llegaría una alergia que no es de ningún plato.
    """
    return unir_comentarios({r.pase_id: r.pase for r in renglones}.values())


def vaciar(visita, pedido, pase, renglones):
    """El pedido ya entró: queda anotado quién lo envió y se empieza otra ronda."""
    enviado = {}
    for r in renglones:
        enviado.setdefault(r.pase_id, []).append({"plato": r.plato_id, "cantidad": r.cantidad})
    # Los que quitó otra persona se quedan: su dueño quizás no ha mirado el
    # celular, y tiene que saber que eso no fue y poder pedirlo después.
    renglones_de(visita).delete()
    # Uno por uno a propósito: son los de una mesa, y cada cual lleva lo suyo.
    PaseMesa.objects.filter(visita=visita).exclude(id__in=enviado).exclude(enviado=[]).update(enviado=[])
    for pase_id, suyo in enviado.items():
        PaseMesa.objects.filter(pk=pase_id).update(enviado=suyo, comentario="")
    visita.ultimo_pedido, visita.enviado_por, visita.enviado_en = pedido, pase, timezone.now()
    visita.version += 1
    visita.save(update_fields=["ultimo_pedido", "enviado_por", "enviado_en", "version"])
