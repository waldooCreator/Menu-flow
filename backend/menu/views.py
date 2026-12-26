from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.exceptions import ParseError, UnsupportedMediaType
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from configuracion.helpers import config
from nucleo.permisos import LecturaYEscritura, TienePermiso, tiene_permiso

# La carta se lee sin sesión (es lo que ve el cliente) y la edita quien tenga
# `admin.menu` (SPEC-027; antes `AdminOSoloLectura` con `is_staff`).
CartaPublica = LecturaYEscritura(lectura=None, escritura=("admin.menu",))

from .modelos_3d import (
    MB,
    MEDIDA_MAXIMA_CM,
    MEDIDA_MINIMA_CM,
    SIN_VIGENTE,
    TRABAJO_EN_CURSO,
    UN_DECIMAL,
    ArchivoInvalido,
    ConflictoModelo,
    cambiar_publicacion,
    encolar_archivo_nuevo,
    encolar_reescalado,
    guardar_usdz_propio,
    mensaje_de_peso,
    quitar_modelo,
    quitar_usdz_propio,
    validar_glb,
    validar_usdz,
)
from .models import Categoria, Etiqueta, Modelo3D, ObservacionRapida, Plato
from .promociones import VISIBLES_AL_CLIENTE, estado_promocion
from .serializers import (
    CategoriaSerializer,
    EtiquetaSerializer,
    Modelo3DSerializer,
    ObservacionRapidaSerializer,
    PlatoLecturaSerializer,
    PlatoPanelSerializer,
    PlatoSerializer,
)


class CategoriaViewSet(viewsets.ModelViewSet):
    """Lectura pública (la usa la página del cliente), escritura solo admin."""

    queryset = Categoria.objects.all()
    serializer_class = CategoriaSerializer
    permission_classes = [CartaPublica]


class EtiquetaViewSet(viewsets.ModelViewSet):
    queryset = Etiqueta.objects.all()
    serializer_class = EtiquetaSerializer
    permission_classes = [CartaPublica]


class ObservacionRapidaViewSet(viewsets.ModelViewSet):
    """
    Lectura pública (el carrito las muestra), escritura solo admin.

    Tres niveles (SPEC-003): `?generales=1` solo las que aplican a todos;
    `?categoria=<id>` las de esa sección (sin plato); `?plato=<id>` las de ese
    plato. Sin filtro, todas — es lo que consume el panel.

    Filtrado a mano en vez de `filterset_fields`: los tres niveles se
    distinguen por DOS campos nulos a la vez (plato Y categoria vacíos =
    general), algo que un filtro declarativo por campo no expresa limpio.
    """

    queryset = ObservacionRapida.objects.all()
    serializer_class = ObservacionRapidaSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        if params.get("generales"):
            qs = qs.filter(plato__isnull=True, categoria__isnull=True)
        elif params.get("plato"):
            qs = qs.filter(plato_id=params["plato"])
        elif params.get("categoria"):
            qs = qs.filter(categoria_id=params["categoria"], plato__isnull=True)
        if params.get("activo"):
            qs = qs.filter(activo=params["activo"] not in ("0", "false"))
        return qs
    # Las generales se editan en Cobro y las de plato/categoría en la carta.
    permission_classes = [LecturaYEscritura(lectura=None, escritura=("admin.menu", "admin.cobro"))]


class PlatoViewSet(viewsets.ModelViewSet):
    """
    Lectura pública con TODOS los platos, incluidos los agotados: la página
    del cliente los muestra en gris, no los oculta (SPEC-003). Escritura
    solo admin, y con un serializador distinto (recibe IDs, no nombres).
    """

    # `modelo_3d` (SPEC-026) en el mismo JOIN: la URL del modelo no cuesta una consulta por plato.
    queryset = (
        Plato.objects.select_related("categoria", "modelo_3d")
        .prefetch_related("etiquetas", "observaciones", "componentes")
        .all()
    )

    def list(self, request, *args, **kwargs):
        """
        Las promociones que no están vigentes (ni agotadas) no salen de la API
        pública (SPEC-023). Se filtran en Python y no en la consulta porque la
        vigencia depende de la hora, los días y una franja que puede cruzar la
        medianoche: son pocas filas, y la regla vive en un solo sitio.

        El panel pide `?todas=1` para ver también las programadas, vencidas y
        apagadas. Solo se respeta para el administrador: una promo que arranca
        el viernes no debe poder leerse por la API el martes.
        """
        if request.query_params.get("todas") and tiene_permiso(request.user, "admin.menu"):
            return super().list(request, *args, **kwargs)
        platos = [
            p for p in self.filter_queryset(self.get_queryset())
            if not p.es_promocion or estado_promocion(p) in VISIBLES_AL_CLIENTE
        ]
        pagina = self.paginate_queryset(platos)
        if pagina is not None:
            return self.get_paginated_response(self.get_serializer(pagina, many=True).data)
        return Response(self.get_serializer(platos, many=True).data)

    def destroy(self, request, *args, **kwargs):
        """
        Un plato o una promoción con ventas no se borra: el historial
        congelado lo referencia (PROTECT). Se responde con qué hacer en su
        lugar, en vez de un error 500.
        """
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            plato = self.get_object()
            sugerencia = "apágala" if plato.es_promocion else "márcalo agotado"
            return Response(
                {"detalle": f"«{plato.nombre}» tiene ventas registradas: {sugerencia} en su lugar."},
                status=status.HTTP_409_CONFLICT,
            )

    def get_serializer_context(self):
        # Las generales y las de categoría, una sola vez para todos los
        # platos de esta página: resolverlas por plato serían N+1 consultas.
        contexto = super().get_serializer_context()
        contexto["observaciones_generales"] = list(
            ObservacionRapida.objects.filter(
                plato__isnull=True, categoria__isnull=True, activo=True)
        )
        por_categoria = {}
        de_categorias = ObservacionRapida.objects.filter(
            categoria__isnull=False, plato__isnull=True, activo=True)
        for o in de_categorias:
            por_categoria.setdefault(o.categoria_id, []).append(o)
        contexto["observaciones_por_categoria"] = por_categoria
        # SPEC-026: el interruptor general, una vez por petición y no por plato. `is True`:
        # solo un sí/no en Sí lo enciende, nunca un texto que alguien escribió en la clave.
        contexto["ar_activa"] = config("realidad-aumentada-activa", False) is True
        return contexto
    permission_classes = [CartaPublica]
    filterset_fields = ["categoria", "disponible"]

    def get_serializer_class(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            # El estado 3D de cada plato (SPEC-026, P10) solo lo ve el panel, como `?todas=1`.
            if self.request.query_params.get("todas") and tiene_permiso(self.request.user, "admin.menu"):
                return PlatoPanelSerializer
            return PlatoLecturaSerializer
        return PlatoSerializer


class DisponibilidadPlatoView(APIView):
    """Cambia solo disponibilidad desde cocina (SPEC-017)."""

    permission_classes = [TienePermiso("cocina.tablero", "admin.menu")]

    def post(self, request, pk):
        disponible = request.data.get("disponible")
        if not isinstance(disponible, bool):
            return Response(
                {"detalle": "Indica disponible como verdadero o falso."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            # `of=("self",)`: el orden por defecto del plato cruza con su
            # categoría, que en una promoción es nula (SPEC-023), y Postgres
            # no bloquea el lado nulo de un JOIN. Se bloquea solo el plato.
            plato = Plato.objects.select_for_update(of=("self",)).filter(pk=pk).first()
            if plato is None:
                return Response(
                    {"detalle": "Ese plato no existe."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if plato.disponible != disponible:
                plato.disponible = disponible
                plato.disponible_cambiado_por = request.user
                plato.disponible_cambiado_en = timezone.now()
                plato.save(update_fields=[
                    "disponible", "disponible_cambiado_por", "disponible_cambiado_en",
                ])

        return Response({
            "id": plato.id,
            "nombre": plato.nombre,
            "disponible": plato.disponible,
            "disponible_cambiado_por": (
                plato.disponible_cambiado_por.username
                if plato.disponible_cambiado_por else None
            ),
            "disponible_cambiado_en": plato.disponible_cambiado_en,
        })


# --- SPEC-026: el modelo 3D de un plato, desde el panel --------------------------

# Lo que agrega el multipart al archivo (límites, cabeceras de la parte y el campo
# `confirmado`): el Content-Length puede pasarse del máximo en esto sin que el archivo lo haga.
MARGEN_MULTIPART = 64 * 1024
PLATO_NO_EXISTE = "Ese plato no existe."
PROMOCION_SIN_MODELO = "Las promociones no llevan modelo 3D: solo los platos del menú."


class Rechazo(Exception):
    """Una respuesta de error con el formato de la casa, `{"detalle": "…"}`."""

    def __init__(self, detalle, estado=status.HTTP_400_BAD_REQUEST):
        super().__init__(detalle)
        self.detalle, self.estado = detalle, estado


class VistaModelo3D(APIView):
    """
    Base de los endpoints del modelo 3D (SPEC-026). Solo el administrador, también desde la
    API (S1, regla 4). Los errores salen como `{"detalle": "…"}` en palabras, nunca como HTML
    (P7): un archivo que no sirve (400), lo que no se puede hacer con el modelo como está (409)
    y un cuerpo que no se puede leer (400).
    """

    permission_classes = [TienePermiso("admin.menu")]
    parser_classes = [MultiPartParser, JSONParser]

    def handle_exception(self, exc):
        if isinstance(exc, Rechazo):
            return Response({"detalle": exc.detalle}, status=exc.estado)
        if isinstance(exc, ConflictoModelo):
            return Response({"detalle": str(exc)}, status=status.HTTP_409_CONFLICT)
        if isinstance(exc, ArchivoInvalido):
            return Response({"detalle": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if isinstance(exc, (ParseError, UnsupportedMediaType)):
            return Response(
                {"detalle": "No se pudo leer lo que se envió: vuelve a intentarlo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().handle_exception(exc)

    def plato(self, pk, *, para_agregar=False):
        """El plato, o 404. Agregarle algo a una promoción es un 400 (S20)."""
        plato = Plato.objects.filter(pk=pk).first()
        if plato is None:
            raise Rechazo(PLATO_NO_EXISTE, status.HTTP_404_NOT_FOUND)
        if para_agregar and plato.es_promocion:
            raise Rechazo(PROMOCION_SIN_MODELO)
        return plato

    @staticmethod
    def campo(request, nombre):
        """Un campo del cuerpo, sea multipart o JSON; None si falta o si el cuerpo no es un objeto."""
        datos = request.data
        return datos.get(nombre) if hasattr(datos, "get") else None

    @staticmethod
    def revisar_largo(request, maximo_mb):
        """
        S5: el peso se mira ANTES de leer el cuerpo. DRF analiza el multipart solo al tocar
        `request.data`, así que un archivo de más no se llega a leer. Sin Content-Length, Django
        lee un cuerpo vacío: no llega ningún archivo y responde 400.
        """
        try:
            largo = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            largo = 0
        if largo > maximo_mb * MB + MARGEN_MULTIPART:
            raise Rechazo(mensaje_de_peso(largo, maximo_mb), status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)

    def archivo(self, request, maximo_mb, tipo):
        """El archivo subido en `archivo`. Ya leído, si pesa más del máximo, también es un 413 (S5)."""
        archivo = self.campo(request, "archivo")
        if not isinstance(archivo, UploadedFile):
            raise Rechazo(f"No llegó ningún archivo {tipo}: elígelo y vuelve a subirlo.")
        if archivo.size > maximo_mb * MB:
            raise Rechazo(mensaje_de_peso(archivo.size, maximo_mb), status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        return archivo

    def estado(self, request, plato, codigo=status.HTTP_200_OK):
        """La respuesta de todas las acciones: el estado del modelo como queda (`GET …/modelo-3d/`)."""
        modelo = Modelo3D.objects.select_related("cambiado_por").filter(pk=plato.pk).first()
        return Response(Modelo3DSerializer(modelo, context={"request": request}).data, status=codigo)


class Modelo3DPlatoView(VistaModelo3D):
    """
    /api/platos/<id>/modelo-3d/ (SPEC-026, solo el administrador):

    - GET: el estado completo, los límites vigentes y `procesador_activo` (S23). Sin modelo,
      `"estado": "sin_modelo"`.
    - POST (multipart, `archivo` .glb): revisa el archivo y encola su optimización → 202. El
      vigente, su USDZ, su publicación y sus medidas NO se tocan hasta que el nuevo quede listo
      (D23, S12). Lo que no sirve se rechaza en palabras sin guardar nada (S2).
    - PATCH (JSON `{"publicado": true|false}`): «Publicar en AR». Encenderlo sin archivo
      vigente → 409; apagarlo se permite siempre.
    - DELETE: quita el modelo y sus archivos (S18) → 204.
    """

    def get(self, request, pk):
        return self.estado(request, self.plato(pk))

    def post(self, request, pk):
        maximo = settings.MODELO_3D_PESO_MAXIMO_MB
        self.revisar_largo(request, maximo)
        plato = self.plato(pk, para_agregar=True)
        archivo = self.archivo(request, maximo, ".glb")
        validar_glb(archivo)
        try:
            encolar_archivo_nuevo(plato, archivo, request.user)
        except IntegrityError:
            # El plato se borró mientras subía el archivo; el pendiente ya se borró.
            raise Rechazo(PLATO_NO_EXISTE, status.HTTP_404_NOT_FOUND) from None
        return self.estado(request, plato, status.HTTP_202_ACCEPTED)

    def patch(self, request, pk):
        publicado = self.campo(request, "publicado")
        if not isinstance(publicado, bool):
            raise Rechazo("Indica publicado como verdadero o falso.")
        plato = self.plato(pk, para_agregar=publicado)
        try:
            cambiar_publicacion(plato, publicado, request.user)
        except IntegrityError:
            # Defensa: la restricción de la base dice lo mismo que la vista.
            raise ConflictoModelo(SIN_VIGENTE) from None
        return self.estado(request, plato)

    def delete(self, request, pk):
        quitar_modelo(self.plato(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class Modelo3DMedidaView(VistaModelo3D):
    """
    POST /api/platos/<id>/modelo-3d/medida/ (SPEC-026, spec §7): JSON `{"eje": "ancho|fondo|alto",
    "cm": 26.0}`, de 1 a 200 cm. Encola el reescalado del archivo vigente a esa medida → 202.
    Con un trabajo en curso o sin archivo vigente, 409. Reescalar no despublica (pregunta 19).
    """

    def post(self, request, pk):
        plato = self.plato(pk, para_agregar=True)
        eje = self.campo(request, "eje")
        if eje not in {valor for valor, _ in Modelo3D.EJES}:
            raise Rechazo("Elige qué medida corregir: ancho, fondo o alto.")
        cm = self.centimetros(self.campo(request, "cm"))

        modelo = Modelo3D.objects.filter(pk=plato.pk).first()
        if modelo is None or not modelo.archivo:
            raise ConflictoModelo(SIN_VIGENTE)
        if modelo.en_curso:
            raise ConflictoModelo(TRABAJO_EN_CURSO)
        if not getattr(modelo, f"{eje}_cm"):
            # Un factor de escala sobre 0 no existe.
            raise Rechazo(f"El modelo no tiene {eje} que corregir: corrige otra de sus medidas.")
        # Bloquea la fila y vuelve a mirar el estado: entre tanto pudo llegar otro trabajo.
        encolar_reescalado(modelo, eje, cm, request.user)
        return self.estado(request, plato, status.HTTP_202_ACCEPTED)

    @staticmethod
    def centimetros(valor):
        """La medida real, en cm con un decimal, de 1 a 200. Un sí/no o un texto que no es número, 400."""
        error = Rechazo(
            f"Escribe la medida real en centímetros, de {MEDIDA_MINIMA_CM} a {MEDIDA_MAXIMA_CM} cm."
        )
        if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
            raise error
        try:
            cm = Decimal(str(valor).strip().replace(",", "."))
            if not cm.is_finite():
                raise error
            cm = cm.quantize(UN_DECIMAL, rounding=ROUND_HALF_UP)
        except InvalidOperation:
            raise error from None
        if not MEDIDA_MINIMA_CM <= cm <= MEDIDA_MAXIMA_CM:
            raise error
        return cm


class Modelo3DUsdzView(VistaModelo3D):
    """
    /api/platos/<id>/modelo-3d/usdz/ (SPEC-026, spec §8), el plan B del iPhone:

    - POST (multipart, `archivo` .usdz y `confirmado=true`): solo con un GLB vigente y sin un
      trabajo en curso (409). Se revisa que esté bien formado (S11), no se procesa ni se mide
      (pregunta 13). El anterior pasa a «retirados» → 200.
    - DELETE: quita el USDZ propio; el iPhone vuelve al que genera el visor → 204.
    """

    def post(self, request, pk):
        maximo = settings.MODELO_3D_USDZ_PESO_MAXIMO_MB
        self.revisar_largo(request, maximo)
        plato = self.plato(pk, para_agregar=True)
        # Antes de leer el cuerpo: si no se puede guardar, no se lee.
        modelo = Modelo3D.objects.filter(pk=plato.pk).first()
        if modelo is None or not modelo.archivo:
            raise ConflictoModelo(SIN_VIGENTE)
        if modelo.en_curso:
            raise ConflictoModelo(TRABAJO_EN_CURSO)

        archivo = self.archivo(request, maximo, ".usdz")
        if str(self.campo(request, "confirmado")).strip().lower() != "true":
            raise Rechazo(
                "Confirma que revisaste el USDZ en un iPhone y que mide lo mismo que el modelo."
            )
        validar_usdz(archivo)
        guardar_usdz_propio(plato, archivo, request.user)
        return self.estado(request, plato)

    def delete(self, request, pk):
        quitar_usdz_propio(self.plato(pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
