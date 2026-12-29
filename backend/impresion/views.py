"""
La API de las impresoras (SPEC-028, A). Dos públicos distintos:

- **El panel** (Ajustes › Impresoras y los botones «Imprimir»), con la sesión
  y los permisos de siempre.
- **El puente**, el programa del local, con su propio token. Solo ve los
  trabajos de SUS impresoras y no sirve para nada más del sistema.
"""

import re
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from estaciones.models import Estacion
from nucleo.permisos import TienePermiso, tiene_permiso

from . import cola, papeles
from .lanzar import a_mano, buscar
from .models import DestinoCaja, Impresora, Puente
from .models import TrabajoImpresion as T
from .serializers import (
    ImpresoraSerializer,
    LugarCajaSerializer,
    LugarEstacionSerializer,
    PuenteSerializer,
    TrabajoSerializer,
    lugar_caja,
    lugar_estacion,
)
from .vinculacion import AutenticacionPuente, CodigoInvalido, EsPuente, crear_codigo, vincular

PERMISO = "admin.impresoras"


def _error(detalle, codigo_http, codigo=None):
    datos = {"detalle": detalle}
    if codigo:
        datos["codigo"] = codigo
    return Response(datos, status=codigo_http)


# ==========================================================================
# Ajustes › Impresoras
# ==========================================================================

class ImpresoraViewSet(viewsets.ModelViewSet):
    serializer_class = ImpresoraSerializer
    permission_classes = [TienePermiso(PERMISO)]
    # Son pocas y la pantalla las muestra todas juntas.
    pagination_class = None
    queryset = Impresora.objects.select_related("puente")

    def perform_destroy(self, impresora):
        with transaction.atomic():
            # Las estaciones que iban solo con este papel vuelven a la
            # pantalla: si no, dejarían de ver los pedidos sin que nadie avise.
            Estacion.objects.filter(impresora=impresora).update(usa_pantalla=True)
            impresora.trabajos.filter(estado__in=T.EN_COLA).exclude(papel=T.PRUEBA).update(
                estado=T.FALLIDO, terminado_en=timezone.now(), error="Se quitó esa impresora.")
            impresora.delete()

    @action(detail=True, methods=["post"])
    def probar(self, request, pk=None):
        """
        Manda una prueba. Sin computador conectado no se encola: saldría sola
        media hora después, cuando ya nadie sabe qué es ese papel.
        """
        impresora = self.get_object()
        if not impresora.activa:
            return _error("Esta impresora está apagada. Enciéndala para probarla.", 409)
        if impresora.puente is None:
            return _error("Conecte primero el computador que imprime.", 409)
        if not impresora.conectada:
            return _error(
                f"El computador «{impresora.puente.nombre}» está sin conexión. "
                "Revise que esté encendido y con internet.", 409)
        titulo, contenido = papeles.prueba(impresora)
        trabajo = cola.encolar(impresora, T.PRUEBA, titulo, contenido)
        return Response(TrabajoSerializer(trabajo).data, status=201)


class LugaresView(APIView):
    """GET /api/impresion/lugares/ — en qué impresora sale cada cosa."""

    permission_classes = [TienePermiso(PERMISO)]

    def get(self, request):
        return Response({
            "estaciones": [lugar_estacion(e) for e in Estacion.objects.all()],
            "caja": lugar_caja(DestinoCaja.actual()),
        })


class LugarEstacionView(APIView):
    permission_classes = [TienePermiso(PERMISO)]

    def patch(self, request, pk):
        estacion = Estacion.objects.select_related("impresora").filter(pk=pk).first()
        if estacion is None:
            return _error("Esa estación no existe.", 404)
        datos = LugarEstacionSerializer(estacion, data=request.data, partial=True)
        datos.is_valid(raise_exception=True)
        return Response(lugar_estacion(datos.save()))


class LugarCajaView(APIView):
    permission_classes = [TienePermiso(PERMISO)]

    def patch(self, request):
        datos = LugarCajaSerializer(DestinoCaja.actual(), data=request.data, partial=True)
        datos.is_valid(raise_exception=True)
        return Response(lugar_caja(datos.save()))


class PuenteViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Los computadores que imprimen. Quitar uno lo deja sin entrada al instante
    (su token se va con él); sus impresoras se quedan, esperando otro.
    """

    serializer_class = PuenteSerializer
    permission_classes = [TienePermiso(PERMISO)]
    pagination_class = None
    queryset = Puente.objects.all()

    @action(detail=False, methods=["post"])
    def codigo(self, request):
        codigo, vence_en = crear_codigo()
        return Response({"codigo": codigo, "vence_en": vence_en}, status=201)


class TrabajoViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """`?estado=fallido`: los papeles que no salieron, con qué hacer con cada uno."""

    serializer_class = TrabajoSerializer
    permission_classes = [TienePermiso(PERMISO)]
    pagination_class = None
    TOPE = 200

    def get_queryset(self):
        return T.objects.select_related("impresora").order_by("-id")

    def list(self, request, *args, **kwargs):
        cola.caducar()
        trabajos = self.get_queryset()
        estado = request.query_params.get("estado")
        if estado:
            trabajos = trabajos.filter(estado=estado)
        return Response(self.get_serializer(trabajos[:self.TOPE], many=True).data)

    @action(detail=True, methods=["post"])
    def reintentar(self, request, pk=None):
        impresora = None
        if request.data.get("impresora") not in (None, ""):
            impresora = Impresora.objects.filter(pk=_entero(request.data["impresora"])).first()
            if impresora is None:
                return _error("Esa impresora no existe.", 400)
        trabajo = self.get_object()
        try:
            trabajo = cola.reintentar(trabajo.pk, impresora)
        except cola.SinImpresora as e:
            return _error(str(e), 409, "sin_impresora")
        if trabajo is None:
            return _error("Ese papel ya no está en la lista de los que fallaron.", 409)
        return Response(self.get_serializer(trabajo).data)

    @action(detail=True, methods=["post"])
    def descartar(self, request, pk=None):
        trabajo = cola.descartar(self.get_object().pk)
        if trabajo is None:
            return _error("Ese papel ya salió o se está imprimiendo.", 409)
        return Response(self.get_serializer(trabajo).data)


def _entero(valor):
    """Un id que llega del navegador; lo que no sea un número no encuentra nada."""
    try:
        return int(valor)
    except (TypeError, ValueError):
        return -1


# Lista fija: descargar «lo que haya en la carpeta» publicaría cualquier cosa
# que alguien dejara ahí.
ARCHIVOS_DEL_PROGRAMA = (
    "puente_impresion.py", "LEAME.md", "instalar-windows.bat", "instalar-linux.sh",
)
# El de Windows, en un solo archivo. No está en el repositorio: lo arma y lo
# prueba GitHub (`.github/workflows/programa-windows.yml`) y se copia a la
# misma carpeta al instalar MenúFlow.
PROGRAMA_WINDOWS = "MenuFlow-Impresion.exe"


class ProgramaView(APIView):
    """
    GET /api/impresion/programa/ — el programa del local en un .zip.

    Lleva además `servidor.txt` con la dirección de este sitio: así el
    programa la propone y no hay que dictarla ni escribirla.

    `?sistema=windows&codigo=482913` → un solo .exe, que lleva la dirección y
    el número en el nombre: se le da doble clic y queda conectado. Sin ese
    archivo en el servidor se entrega el .zip, que también sirve en Windows.
    """

    permission_classes = [TienePermiso(PERMISO)]

    def get(self, request):
        carpeta = Path(settings.PUENTE_IMPRESION_DIR)
        if any(not (carpeta / nombre).is_file() for nombre in ARCHIVOS_DEL_PROGRAMA):
            return _error(
                "El programa de impresión no está en este servidor. "
                "Pídaselo a quien le instaló MenúFlow.", 404)
        if request.query_params.get("sistema") == "windows" and (carpeta / PROGRAMA_WINDOWS).is_file():
            codigo = request.query_params.get("codigo", "")
            # En un nombre de archivo Windows no deja usar los dos puntos del puerto.
            sitio = request.get_host().replace(":", "~")
            nombre = f"MenuFlow-Impresion_{codigo if re.fullmatch('[0-9]{6}', codigo) else ''}_{sitio}.exe"
            return FileResponse(
                (carpeta / PROGRAMA_WINDOWS).open("rb"), as_attachment=True, filename=nombre,
                content_type="application/vnd.microsoft.portable-executable")
        archivo = BytesIO()
        with ZipFile(archivo, "w", ZIP_DEFLATED) as zip_:
            for nombre in ARCHIVOS_DEL_PROGRAMA:
                contenido = (carpeta / nombre).read_bytes()
                if nombre.endswith(".bat"):
                    # cmd.exe se enreda con los saltos de línea de Linux.
                    contenido = contenido.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                info = ZipInfo(f"menuflow-impresion/{nombre}", timezone.localtime().timetuple()[:6])
                info.compress_type = ZIP_DEFLATED
                # Que el instalador de Linux conserve el permiso de ejecución.
                info.external_attr = (0o755 if nombre.endswith(".sh") else 0o644) << 16
                zip_.writestr(info, contenido)
            zip_.writestr("menuflow-impresion/servidor.txt", request.build_absolute_uri("/") + "\n")
        respuesta = HttpResponse(archivo.getvalue(), content_type="application/zip")
        respuesta["Content-Disposition"] = 'attachment; filename="menuflow-impresion.zip"'
        return respuesta


# ==========================================================================
# Imprimir a mano
# ==========================================================================

# Imprime cada papel quien ya podía ver esos datos en pantalla.
PERMISOS_POR_PAPEL = {
    T.COMANDA: ("cocina.tablero", "servicio.pedidos"),
    T.CUENTA: ("servicio.pedidos", "caja.cobrar"),
    T.RECIBO: ("caja.cobrar", "caja.libro"),
    T.DOMICILIO: ("servicio.pedidos", "caja.cobrar"),
    T.CIERRE_TURNO: ("caja.turnos", "admin.turnos"),
}


class ImprimirView(APIView):
    """
    POST /api/impresion/imprimir/ `{papel, id, propina?}`

    `id` es el de la comanda, la cuenta (cuenta y recibo), el PEDIDO
    (domicilio) o el turno. 409 `sin_impresora` cuando no hay en qué imprimir.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        papel = request.data.get("papel")
        if papel not in PERMISOS_POR_PAPEL:
            return _error("Ese papel no se puede imprimir.", 400)
        if not tiene_permiso(request.user, *PERMISOS_POR_PAPEL[papel]):
            return _error("Su usuario no tiene permiso para imprimir esto.", 403)

        extra = {}
        if papel == T.CUENTA and request.data.get("propina") not in (None, ""):
            propina = request.data["propina"]
            try:
                propina = None if isinstance(propina, (bool, float)) else int(propina)
            except (TypeError, ValueError):
                propina = None
            if propina is None or not 0 <= propina <= 10**9:
                return _error("La propina debe ser un número en pesos, desde cero.", 400)
            extra["propina"] = propina

        objeto = buscar(papel, _entero(request.data.get("id")))
        if objeto is None:
            return _error("Eso que quiere imprimir ya no existe.", 404)
        if papel == T.CIERRE_TURNO and not self._puede_ver_turno(request.user, objeto):
            return _error("Solo puede imprimir el cierre de su propio turno.", 403)
        try:
            trabajo = a_mano(papel, objeto, **extra)
        except cola.SinImpresora as e:
            return _error(str(e), 409, "sin_impresora")
        except papeles.PapelInvalido as e:
            return _error(str(e), 400)
        return Response(TrabajoSerializer(trabajo).data, status=201)

    @staticmethod
    def _puede_ver_turno(usuario, turno):
        """El propio; el de otro, quien lo puede cerrar o quien audita los turnos."""
        from ventas.operaciones import puede_cerrar_turno

        return puede_cerrar_turno(usuario, turno) or tiene_permiso(usuario, "admin.turnos")


# ==========================================================================
# El puente
# ==========================================================================

class VincularView(APIView):
    """POST /api/puente/vincular/ — el número de seis cifras por un token."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            token = vincular(
                request.data.get("codigo"), request.data.get("nombre"), request.data.get("sistema"),
                request.data.get("anterior"))
        except CodigoInvalido as e:
            return _error(str(e), 400)
        return Response({"token": token}, status=201)


class _VistaPuente(APIView):
    authentication_classes = [AutenticacionPuente]
    permission_classes = [EsPuente]

    # El puente pregunta cada dos segundos; anotar cada vez que lo hizo sería
    # escribir en la base 40.000 veces al día para decir lo mismo.
    CADA_CUANTO = timedelta(seconds=10)

    def anotar_visto(self, puente):
        ahora = timezone.now()
        if puente.visto_en is None or puente.visto_en < ahora - self.CADA_CUANTO:
            Puente.objects.filter(pk=puente.pk).update(visto_en=ahora)


def _limpiar_vistas(lista):
    """Lo que el puente dice que encontró, recortado: va directo a una pantalla."""
    limpias = []
    for v in lista[:100] if isinstance(lista, list) else []:
        if not isinstance(v, dict):
            continue
        red = v.get("conexion") == Impresora.RED
        campo = "direccion" if red else "cola"
        valor = str(v.get(campo) or "").strip()[:200]
        if not valor:
            continue
        fila = {
            campo: valor, "nombre": str(v.get("nombre") or valor).strip()[:120],
            "conexion": Impresora.RED if red else Impresora.SISTEMA,
        }
        if red and 0 < _entero(v.get("puerto")) < 65536:
            fila["puerto"] = _entero(v.get("puerto"))
        limpias.append(fila)
    return limpias


class LatidoView(_VistaPuente):
    """POST /api/puente/latido/ — «sigo aquí, y esto es lo que veo»."""

    def post(self, request):
        cambios = {"visto_en": timezone.now()}
        if "impresoras_vistas" in request.data:
            cambios["impresoras_vistas"] = _limpiar_vistas(request.data["impresoras_vistas"])
        Puente.objects.filter(pk=request.auth.pk).update(**cambios)
        cola.caducar()
        cola.limpiar()
        return Response({"ok": True})


class TomarView(_VistaPuente):
    """POST /api/puente/tomar/ — lo que hay que imprimir ahora."""

    def post(self, request):
        self.anotar_visto(request.auth)
        return Response(cola.tomar(request.auth))


class ResultadoView(_VistaPuente):
    """POST /api/puente/trabajos/<id>/resultado/ `{ok, error}`"""

    def post(self, request, pk):
        self.anotar_visto(request.auth)
        trabajo = cola.anotar_resultado(
            request.auth, pk, request.data.get("ok") is True, request.data.get("error", ""))
        if trabajo is None:
            return _error("Ese trabajo no es de este computador.", 404)
        return Response({"estado": trabajo.estado})
