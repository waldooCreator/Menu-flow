"""
El pase de la visita (SPEC-029, A).

El QR de la mesa es un enlace fijo: quien lo abrió un día podía volver a usarlo
desde su casa. Ahora ese enlace no es la página, es la puerta: el servidor
entrega un pase que solo guarda ese celular y manda a `/mesa`, una dirección que
sin el pase no sirve. Es la que queda en la pestaña, en el historial y en lo
que se comparta. El pase muere al cobrar, al liberar la mesa o con el tiempo, y
todo lo que hace el cliente lo exige.

Lo que NO puede distinguir: una foto del QR leída desde otra parte es, para el
servidor, un escaneo igual a los demás.

Lo que crea o cambia algo se llama con la fila de la mesa bloqueada.
"""

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Max
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.views import View
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from configuracion.helpers import config

from .models import Mesa, PaseMesa, Visita

CLAVE_DURACION = "pase-duracion-horas"
HORAS_DE_FABRICA = 4

GALLETA = "pase_mesa"
# Más que cualquier visita: quien manda es el servidor. Solo hace falta para
# que el celular lo olvide en algún momento.
VIDA_GALLETA = timedelta(days=4)

# Más celulares que estos en una misma visita no es una mesa: es alguien
# pidiendo pases en bucle.
MAX_PASES = 500
# «Deshacer» sale 5 segundos en el salón, pero espera mientras el mesero responde
# qué hacer con el pedido que quedó en cocina.
TIEMPO_PARA_REVERTIR = timedelta(minutes=10)
# Lo que se pidió no hace falta en el carrito después de la visita.
BORRAR_DESPUES_DE = timedelta(hours=24)

NO_EXISTE = {"detalle": "Esa mesa no existe."}
TERMINADA = {
    "detalle": "Para pedir en el restaurante, escanee el QR de su mesa.",
    "codigo": "visita_terminada",
}


def duracion():
    """Lo de Ajustes, o las 4 horas si quedó vacío, en cero o con letras."""
    try:
        horas = float(str(config(CLAVE_DURACION, HORAS_DE_FABRICA)).replace(",", "."))
    except ValueError:
        horas = 0
    return timedelta(hours=horas if 0 < horas <= 72 else HORAS_DE_FABRICA)


def abrir_visita(mesa):
    """
    La visita en curso, o una nueva. Con la fila de la mesa bloqueada.

    Si la anterior se venció sola, la mesa deja de estar habilitada: quien
    llega después no puede heredar el permiso de los de antes.
    """
    ahora = timezone.now()
    actual = mesa.visitas.filter(cerrada_en__isnull=True, vence__gt=ahora).first()
    if actual is not None:
        return actual
    mesa.visitas.filter(cerrada_en__isnull=True).update(cerrada_en=ahora)
    if mesa.pedido_habilitado:
        mesa.pedido_habilitado = False
        mesa.save(update_fields=["pedido_habilitado"])
    Visita.objects.filter(cerrada_en__lt=ahora - BORRAR_DESPUES_DE).delete()
    return Visita.objects.create(mesa=mesa, vence=ahora + duracion())


def alargar(visita):
    visita.vence = timezone.now() + duracion()
    visita.save(update_fields=["vence"])


def habilitar_visita(mesa):
    """El mesero está frente a la mesa: el tiempo arranca otra vez."""
    alargar(abrir_visita(mesa))


def visita_atendida(mesa):
    """
    Un mesero les tomó un pedido: siguen ahí. Sin esto, la visita que abrió
    quien solo miró la carta al mediodía se le acabaría a los que llegaron
    después, recién sentados.
    """
    visita = mesa.visitas.filter(cerrada_en__isnull=True, vence__gt=timezone.now()).first()
    if visita is not None:
        alargar(visita)


def liberar_a_mano(mesa):
    """El mesero la dejó libre. Se anota cómo estaba, por si fue la que no era."""
    como_estaba = {"mesero": mesa.mesero_id, "habilitada": mesa.pedido_habilitado}
    abierta = mesa.visitas.filter(cerrada_en__isnull=True).first()
    mesa.cambiar_estado(Mesa.LIBRE)
    if abierta is not None:
        Visita.objects.filter(pk=abierta.pk).update(al_liberar=como_estaba)


def revertir_liberacion(mesa):
    """
    «Revertir»: vuelven el mesero, el permiso y la visita, con su carrito y los
    pases que ya tenían. Solo si se liberó a mano hace poco y nadie más llegó.
    Devuelve si volvió.
    """
    ahora = timezone.now()
    ultima = mesa.visitas.order_by("-creada").first()
    if (
        ultima is None or ultima.al_liberar is None or ultima.vence <= ahora
        or ultima.cerrada_en is None or ultima.cerrada_en < ahora - TIEMPO_PARA_REVERTIR
    ):
        return False
    antes, ultima.cerrada_en, ultima.al_liberar = ultima.al_liberar, None, None
    ultima.save(update_fields=["cerrada_en", "al_liberar"])
    mesa.pedido_habilitado = antes["habilitada"]
    mesa.mesero = mesa.mesero or get_user_model().objects.filter(
        pk=antes["mesero"], is_active=True).first()
    mesa.save(update_fields=["pedido_habilitado", "mesero"])
    return True


def subir_version_por_plato(sender, instance, **kwargs):
    """
    Van a borrar un plato de la carta y con él sus renglones: el carrito cambia
    y los celulares tienen que saberlo, o alguien enviaría menos de lo que ve.
    """
    ids = set(Visita.objects.filter(
        cerrada_en__isnull=True, pases__renglones__plato=instance).values_list("id", flat=True))
    Visita.objects.filter(id__in=ids).update(version=F("version") + 1)


# --------------------------------------------------------------------------
# El pase de cada celular
# --------------------------------------------------------------------------

def _huella(token):
    return hashlib.sha256(token.encode()).hexdigest()


def pase_de(request, mesa=None):
    """El pase que trae el celular, si sigue vigente (y es de esta mesa)."""
    token = request.COOKIES.get(GALLETA, "")
    if not token:
        return None
    pase = PaseMesa.objects.select_related("visita").filter(huella=_huella(token)).first()
    if pase is None or not pase.visita.vigente:
        return None
    return pase if mesa is None or pase.visita.mesa_id == mesa.id else None


def crear_pase(visita):
    token = secrets.token_urlsafe(24)
    PaseMesa.objects.create(visita=visita, huella=_huella(token))
    return token


def dar_numero(pase):
    """«Comensal 2», en el orden en que van agregando. Con la mesa bloqueada."""
    if pase.numero is None:
        ultimo = pase.visita.pases.aggregate(n=Max("numero"))["n"] or 0
        pase.numero = ultimo + 1
        pase.save(update_fields=["numero"])


class EscanearMesaView(View):
    """
    GET /m/<codigo> — lo que dice el QR impreso. Entrega el pase en una galleta
    que la página no puede leer y manda a `/mesa`.

    Es una redirección del servidor y no de la página a propósito: el navegador
    guarda en el historial a dónde llegó y no por dónde pasó, así que no queda
    un enlace que vuelva a sentar a nadie. `no-store`: si recordara la
    redirección, el próximo escaneo no pasaría por aquí.

    Escanear otra vez en la misma visita conserva el pase: no se pierde lo que
    ya agregó ni aparece como otro comensal.
    """

    http_method_names = ["get", "head"]

    def head(self, request, codigo):
        return self._sin_guardar(HttpResponse())  # alguien mira el enlace: no es un escaneo

    def get(self, request, codigo):
        token, aviso = None, None
        with transaction.atomic():
            mesa = Mesa.objects.select_for_update().filter(codigo=codigo, activa=True).first()
            if mesa is None:
                aviso = "desconocida"
            elif pase_de(request, mesa) is not None:
                token = request.COOKIES[GALLETA]
            else:
                visita = abrir_visita(mesa)
                # Llega gente nueva: el tiempo cuenta desde ella y no desde el
                # primero que leyó este QR. Habilitada no se alarga: con cada
                # escaneo, una mesa olvidada no se cerraría nunca.
                if not mesa.pedido_habilitado:
                    alargar(visita)
                if visita.pases.count() < MAX_PASES:
                    token = crear_pase(visita)
                else:
                    aviso = "llena"

        # `?plato=5&vista=3d`: el enlace de un plato abierto desde la mesa.
        consulta = request.GET.copy()
        consulta.pop("aviso", None)
        if aviso:
            consulta["aviso"] = aviso
        respuesta = HttpResponseRedirect(f"/mesa?{consulta.urlencode()}" if consulta else "/mesa")
        if token:
            respuesta.set_cookie(
                GALLETA, token, max_age=VIDA_GALLETA, httponly=True, samesite="Lax",
                secure=request.is_secure(),
            )
        else:
            respuesta.delete_cookie(GALLETA, samesite="Lax")
        return self._sin_guardar(respuesta)

    @staticmethod
    def _sin_guardar(respuesta):
        respuesta["Cache-Control"] = "no-store"
        return respuesta


class MiVisitaView(APIView):
    """GET /api/visita/ — en qué mesa está este celular, o 403 si en ninguna."""

    permission_classes = [AllowAny]

    def get(self, request):
        pase = pase_de(request)
        mesa = pase and Mesa.objects.select_related("zona").filter(
            pk=pase.visita.mesa_id, activa=True).first()
        if not mesa:
            return Response(TERMINADA, status=403)
        return Response({"codigo": mesa.codigo, "nombre": mesa.nombre, "zona": mesa.zona.nombre})
