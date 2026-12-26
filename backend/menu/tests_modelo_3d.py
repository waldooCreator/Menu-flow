"""Pruebas de SPEC-026 — Realidad Aumentada del Plato."""

import logging
import mimetypes
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest import mock, skipUnless

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.parsers import MultiPartParser
from rest_framework.test import APIClient

from configuracion.models import Parametro
from nucleo.pruebas import con_rol

from . import modelos_3d
from .modelos_3d import (
    MB,
    ArchivoInvalido,
    Resultado,
    aplicar_resultado,
    barrer_huerfanos,
    binario_node,
    borrar_al_confirmar,
    candado,
    devolver_abandonados,
    ejecutar_procesador,
    encolar_archivo_nuevo,
    encolar_reescalado,
    latiendo,
    procesador_activo,
    procesar,
    reclamar_siguiente,
    retirar_vencidos,
    tocar_latido,
    validar_glb,
    validar_usdz,
)
from .models import Categoria, Modelo3D, Plato, ruta_glb, ruta_pendiente, ruta_usdz
from .pruebas_3d import fabricar

# Las carpetas reales, leídas antes de que ninguna prueba cambie los ajustes: ningún archivo
# de las pruebas debe caer en ellas.
PENDIENTES_REALES = Path(settings.MODELO_3D_PENDIENTES_ROOT)
MEDIOS_REALES = Path(settings.MEDIA_ROOT)
# El procesador de verdad (Node), también leído antes de que las pruebas lo cambien por el falso.
NODE_REAL = settings.MODELO_3D_NODE
SCRIPT_REAL = settings.MODELO_3D_SCRIPT
NODE_MODULES = Path(settings.BASE_DIR) / "herramientas" / "modelos3d" / "node_modules"
PROCESADOR_FALSO = Path(__file__).resolve().parent / "pruebas_3d" / "procesador_falso.py"


@override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
class Spec026UrlsHttps(TestCase):
    """
    S17: detrás de un proxy con HTTPS (tailscale serve, nginx) las URLs de
    /media salen con https://. La AR del celular no abre un modelo por http://.
    """

    def setUp(self):
        cache.clear()
        categoria = Categoria.objects.create(nombre="Postres SPEC-026")
        Plato.objects.create(
            categoria=categoria, nombre="Torta de prueba", precio=12000, foto="platos/torta.jpg",
        )

    def _fotos(self, **cabeceras):
        respuesta = APIClient().get("/api/platos/", **cabeceras)
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.data
        platos = datos["results"] if isinstance(datos, dict) else datos
        return [p["foto"] for p in platos if p["nombre"] == "Torta de prueba"]

    def test_con_la_cabecera_del_proxy_la_foto_sale_con_https(self):
        self.assertTrue(self._fotos(HTTP_X_FORWARDED_PROTO="https")[0].startswith("https://"))

    def test_sin_la_cabecera_la_foto_sale_con_http(self):
        self.assertTrue(self._fotos()[0].startswith("http://"))


class Spec026ValidacionGlb(SimpleTestCase):
    """S2–S4: la revisión del GLB subido, antes de guardarlo y sin procesarlo."""

    def rechaza(self, datos, fragmento):
        with self.assertRaises(ArchivoInvalido) as error:
            validar_glb(datos)
        self.assertIn(fragmento, str(error.exception))
        return str(error.exception)

    def con_imagenes(self, *imagenes, tipo="image/png"):
        gltf, binario = fabricar.triangulo()
        for datos in imagenes:
            fabricar.agregar_imagen(gltf, binario, datos, tipo)
        return gltf, binario

    # --- Lo que pasa ---------------------------------------------------------

    def test_un_glb_minimo_valido_pasa(self):
        datos = fabricar.glb()
        info = validar_glb(datos)
        self.assertEqual((info.peso, info.mallas, info.triangulos, info.imagenes), (len(datos), 1, 1, 0))

    def test_un_bloque_de_tipo_desconocido_al_final_se_ignora(self):
        gltf, binario = fabricar.triangulo()
        validar_glb(fabricar.glb(gltf, binario, extra=[(0x54584554, b"lo que sea"), (0x1, b"")]))

    def test_cuenta_texturas_pixeles_y_triangulos(self):
        gltf, binario = self.con_imagenes(fabricar.png(64, 32), fabricar.png(16, 16))
        info = validar_glb(fabricar.glb(gltf, binario))
        self.assertEqual((info.imagenes, info.pixeles, info.textura_px), (2, 64 * 32 + 16 * 16, 64))

    def test_texturas_que_suman_justo_el_tope_pasan(self):
        cabecera = fabricar.png_cabecera(8192, 8192)
        gltf, binario = self.con_imagenes(*[cabecera] * 4)
        self.assertEqual(validar_glb(fabricar.glb(gltf, binario)).pixeles, modelos_3d.MAX_PIXELES)

    def test_lee_bytes_una_ruta_o_un_archivo_subido_y_lo_deja_al_principio(self):
        datos = fabricar.glb()
        carpeta = Path(tempfile.mkdtemp(prefix="spec026-glb-"))
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        ruta = carpeta / "modelo.glb"
        ruta.write_bytes(datos)
        subido = SimpleUploadedFile("pollo kiri.glb", datos, content_type="model/gltf-binary")
        for archivo in (datos, ruta, str(ruta), subido):
            with self.subTest(tipo=type(archivo).__name__):
                self.assertEqual(validar_glb(archivo).peso, len(datos))
        self.assertEqual(subido.tell(), 0)
        self.assertEqual(subido.read(), datos)

    def test_draco_y_sparse_pueden_no_tener_buffer_view(self):
        gltf, binario = fabricar.triangulo()
        gltf["extensionsUsed"] = gltf["extensionsRequired"] = ["KHR_draco_mesh_compression"]
        gltf["meshes"][0]["primitives"][0]["extensions"] = {
            "KHR_draco_mesh_compression": {"bufferView": 0, "attributes": {"POSITION": 0}}}
        gltf["accessors"][0].pop("bufferView")
        gltf["accessors"].append({"componentType": 5126, "count": 3, "type": "VEC3", "sparse": {
            "count": 1, "indices": {"bufferView": 0, "componentType": 5125},
            "values": {"bufferView": 0}}})
        validar_glb(fabricar.glb(gltf, binario))

    def test_el_respaldo_de_meshopt_no_trae_datos_y_pasa(self):
        gltf, binario = fabricar.triangulo()
        gltf["extensionsUsed"] = ["EXT_meshopt_compression"]
        gltf["buffers"].append({"byteLength": 36, "extensions": {"EXT_meshopt_compression": {"fallback": True}}})
        gltf["bufferViews"].append({"buffer": 1, "byteLength": 36})
        validar_glb(fabricar.glb(gltf, binario))

    # --- S2: no es un GLB 2.0 ------------------------------------------------

    def test_firma_equivocada(self):
        bloques = [fabricar.bloque_json(fabricar.triangulo()[0])]
        self.rechaza(fabricar.ensamblar(bloques, firma=0x12345678), "firma «glTF»")
        self.rechaza(fabricar.png(), "firma «glTF»")
        self.rechaza(b"glTF", "firma «glTF»")

    def test_version_equivocada(self):
        gltf, binario = fabricar.triangulo()
        bloques = [fabricar.bloque_json(gltf), fabricar.bloque_bin(binario)]
        self.rechaza(fabricar.ensamblar(bloques, version=1), "versión 1")

    def test_longitud_que_no_coincide(self):
        gltf, binario = fabricar.triangulo()
        bloques = [fabricar.bloque_json(gltf), fabricar.bloque_bin(binario)]
        completo = fabricar.ensamblar(bloques)
        self.rechaza(fabricar.ensamblar(bloques, longitud=len(completo) + 4), "incompleto o dañado")
        self.rechaza(completo[:-4], "incompleto o dañado")

    def test_json_roto(self):
        self.rechaza(fabricar.ensamblar([fabricar.bloque_json(b'{"asset": {"version": "2.0"')]),
                     "JSON del modelo está dañado")
        self.rechaza(fabricar.ensamblar([fabricar.bloque_json(b"[1, 2, 3]")]), "JSON del modelo está dañado")
        self.rechaza(fabricar.ensamblar([fabricar.bloque_json(b"\xff\xfe")]), "JSON del modelo está dañado")

    def test_json_que_no_es_gltf_2(self):
        gltf, binario = fabricar.triangulo()
        gltf["asset"]["version"] = "1.0"
        self.rechaza(fabricar.glb(gltf, binario), "no es glTF 2.0")

    def test_json_demasiado_grande(self):
        with mock.patch.object(modelos_3d, "JSON_MAXIMO", 64):
            self.rechaza(fabricar.glb(), "el máximo es")

    def test_json_con_formas_inesperadas(self):
        for clave, valor in (("meshes", {"no": "es lista"}), ("accessors", [1, 2]), ("buffers", "x")):
            with self.subTest(clave=clave):
                gltf, binario = fabricar.triangulo()
                gltf[clave] = valor
                self.rechaza(fabricar.glb(gltf, binario), "dañado")
        gltf, binario = fabricar.triangulo()
        gltf["meshes"][0]["primitives"][0]["attributes"] = ["POSITION"]
        self.rechaza(fabricar.glb(gltf, binario), "dañado")

    def test_un_bin_antes_del_json(self):
        gltf, binario = fabricar.triangulo()
        bloques = [fabricar.bloque_bin(binario), fabricar.bloque_json(gltf)]
        self.rechaza(fabricar.ensamblar(bloques), "primer bloque debe ser el JSON")

    def test_un_bin_repetido_o_fuera_de_lugar(self):
        gltf, binario = fabricar.triangulo()
        json_ = fabricar.bloque_json(gltf)
        bin_ = fabricar.bloque_bin(binario)
        self.rechaza(fabricar.ensamblar([json_, bin_, bin_]), "una sola vez")
        desconocido = fabricar.bloque(0x54584554, b"abcd")
        self.rechaza(fabricar.ensamblar([json_, desconocido, bin_]), "justo después del JSON")
        self.rechaza(fabricar.ensamblar([json_, json_]), "más de un bloque JSON")

    def test_bloques_desalineados_o_cortados(self):
        json_ = fabricar.bloque_json(fabricar.triangulo()[0])
        self.rechaza(fabricar.ensamblar([json_, fabricar.bloque(0x54584554, b"12345")]), "alineado a 4 bytes")
        se_sale = json_ + struct.pack("<II", 400, 0x54584554) + b"12345678"
        self.rechaza(fabricar.ensamblar([se_sale]), "se sale del archivo")
        self.rechaza(fabricar.ensamblar([json_, b"\x08\x00"]), "cortado")
        self.rechaza(fabricar.ensamblar([]), "vacío")

    # --- S3: archivos externos -----------------------------------------------

    def test_uri_externa_en_un_buffer(self):
        gltf, binario = fabricar.triangulo()
        gltf["buffers"][0]["uri"] = "pollo.bin"
        self.rechaza(fabricar.glb(gltf, binario), "archivos externos (el buffer «pollo.bin»)")

    def test_uri_externa_en_una_textura(self):
        gltf, binario = fabricar.triangulo()
        gltf["images"] = [{"uri": "textura.jpg"}]
        self.rechaza(fabricar.glb(gltf, binario), "archivos externos (la textura «textura.jpg»)")
        gltf["images"] = [{"uri": "data:image/png;base64,iVBORw0KGgo="}]
        self.rechaza(fabricar.glb(gltf, binario), "datos incrustados como texto")

    # --- S4: extensiones -----------------------------------------------------

    def test_ktx2_se_rechaza_con_su_propio_mensaje(self):
        for donde in ("extensionsRequired", "extensionsUsed"):
            with self.subTest(donde=donde):
                gltf, binario = fabricar.triangulo()
                gltf[donde] = ["KHR_texture_basisu"]
                self.rechaza(fabricar.glb(gltf, binario), "KTX2")
        gltf, binario = self.con_imagenes(b"\xabKTX 20\xbb\r\n\x1a\n", tipo="image/ktx2")
        self.rechaza(fabricar.glb(gltf, binario), "KTX2")

    def test_extension_obligatoria_desconocida(self):
        gltf, binario = fabricar.triangulo()
        gltf["extensionsUsed"] = gltf["extensionsRequired"] = ["KHR_materials_unlit", "EXT_inventada"]
        mensaje = self.rechaza(fabricar.glb(gltf, binario), "«EXT_inventada»")
        self.assertNotIn("KHR_materials_unlit", mensaje)

    def test_extensiones_admitidas_pasan(self):
        gltf, binario = fabricar.triangulo()
        gltf["extensionsUsed"] = gltf["extensionsRequired"] = sorted(modelos_3d.EXTENSIONES_ADMITIDAS)
        gltf["extensionsUsed"] = [*gltf["extensionsUsed"], "EXT_desconocida_pero_opcional"]
        validar_glb(fabricar.glb(gltf, binario))

    # --- Estructura y topes ----------------------------------------------------

    def test_buffer_view_fuera_del_bin(self):
        gltf, binario = fabricar.triangulo()
        gltf["bufferViews"][0]["byteOffset"] = 4
        self.rechaza(fabricar.glb(gltf, binario), "se sale del binario")
        gltf, binario = fabricar.triangulo()
        gltf["buffers"][0]["byteLength"] = 400
        self.rechaza(fabricar.glb(gltf, binario), "más datos de los que trae")
        gltf, binario = fabricar.triangulo()
        gltf["bufferViews"][0]["buffer"] = 3
        self.rechaza(fabricar.glb(gltf, binario), "no existe")

    def test_datos_sin_bloque_binario(self):
        self.rechaza(fabricar.glb(fabricar.triangulo()[0], None), "no trae el bloque binario")

    def test_un_buffer_de_mas_sin_datos(self):
        gltf, binario = fabricar.triangulo()
        gltf["buffers"].append({"byteLength": 36})
        self.rechaza(fabricar.glb(gltf, binario), "un solo bloque binario")

    def test_accessor_sin_datos(self):
        gltf, binario = fabricar.triangulo()
        gltf["accessors"][0].pop("bufferView")
        self.rechaza(fabricar.glb(gltf, binario), "el accessor 0 no tiene datos")

    def test_sin_ninguna_malla_con_vertices(self):
        gltf, binario = fabricar.triangulo()
        gltf["meshes"][0]["primitives"][0]["attributes"] = {"NORMAL": 0}
        self.rechaza(fabricar.glb(gltf, binario), "ninguna malla con vértices")
        gltf.pop("meshes")
        self.rechaza(fabricar.glb(gltf, binario), "ninguna malla con vértices")

    def test_topes_de_cantidades(self):
        casos = {
            "nodes": ("demasiados nodos", modelos_3d.MAX_NODOS),
            "materials": ("demasiados materiales", modelos_3d.MAX_MATERIALES),
            "meshes": ("demasiadas mallas", modelos_3d.MAX_MALLAS),
        }
        for clave, (fragmento, maximo) in casos.items():
            with self.subTest(clave=clave):
                gltf, binario = fabricar.triangulo()
                gltf[clave] = [{} for _ in range(maximo + 1)]
                self.rechaza(fabricar.glb(gltf, binario), f"{fragmento}: {maximo + 1:,}".replace(",", "."))

    def test_demasiadas_texturas(self):
        gltf, binario = self.con_imagenes(fabricar.png())
        gltf["images"] *= modelos_3d.MAX_IMAGENES + 1
        self.rechaza(fabricar.glb(gltf, binario), "demasiadas texturas: 65")

    def test_demasiados_elementos_de_datos(self):
        gltf, binario = fabricar.triangulo()
        gltf["accessors"][0]["count"] = modelos_3d.MAX_ELEMENTOS + 1
        self.rechaza(fabricar.glb(gltf, binario), "demasiado grande para procesarlo")

    def test_una_textura_de_mas_de_8192_px_de_lado(self):
        gltf, binario = self.con_imagenes(fabricar.png_cabecera(8193, 16))
        self.rechaza(fabricar.glb(gltf, binario), "8.193 × 16 px")

    def test_demasiados_pixeles_entre_todas_las_texturas(self):
        gltf, binario = self.con_imagenes(*[fabricar.png_cabecera(8192, 8192)] * 5)
        self.rechaza(fabricar.glb(gltf, binario), "millones de píxeles")

    def test_textura_danada_o_de_tipo_no_admitido(self):
        gltf, binario = self.con_imagenes(b"esto no es una imagen")
        self.rechaza(fabricar.glb(gltf, binario), "dañada o no es una imagen")
        gltf, binario = self.con_imagenes(fabricar.png(), tipo="image/gif")
        self.rechaza(fabricar.glb(gltf, binario), "tipo no admitido")
        gltf, binario = self.con_imagenes(fabricar.png())
        gltf["images"][0].pop("mimeType")
        self.rechaza(fabricar.glb(gltf, binario), "no trae sus datos")


class Spec026ValidacionUsdz(SimpleTestCase):
    """S11: el USDZ propio se revisa como paquete; no se abre ni se mide."""

    def rechaza(self, datos, fragmento):
        with self.assertRaises(ArchivoInvalido) as error:
            validar_usdz(datos)
        self.assertIn(fragmento, str(error.exception))

    def test_uno_valido_pasa(self):
        validar_usdz(fabricar.usdz())
        con_texturas = fabricar.usdz((
            ("plato.usda", b"#usda 1.0\n"), ("0/base.png", fabricar.png()), ("0/rugosidad.jpg", b"\xff\xd8"),
        ))
        validar_usdz(con_texturas)
        validar_usdz(SimpleUploadedFile("plato.usdz", con_texturas))

    def test_comprimido_con_deflate(self):
        self.rechaza(fabricar.usdz(comprimir=True), "comprimido")

    def test_rutas_no_permitidas(self):
        for nombre in ("../modelo.usdc", "texturas/../../x.usdc", "/modelo.usdc", "texturas\\x.usdc", "C:x.usdc"):
            with self.subTest(nombre=nombre):
                self.rechaza(fabricar.usdz(((nombre, fabricar.USDC_FALSO),)), "ruta no permitida")

    def test_el_primer_archivo_debe_ser_la_escena(self):
        datos = fabricar.usdz((("textura.png", fabricar.png()), ("modelo.usdc", fabricar.USDC_FALSO)))
        self.rechaza(datos, "primer archivo debe ser la escena")

    def test_datos_desalineados(self):
        self.rechaza(fabricar.usdz(alinear_datos=False), "alineados a 64 bytes")

    def test_extension_no_admitida(self):
        datos = fabricar.usdz((("modelo.usdc", fabricar.USDC_FALSO), ("programa.exe", b"MZ")))
        self.rechaza(datos, "«programa.exe»")

    def test_cifrado(self):
        self.rechaza(fabricar.cifrar_primera_entrada(fabricar.usdz()), "cifrado")

    def test_no_es_un_zip_o_esta_vacio(self):
        self.rechaza(fabricar.glb(), "no es un USDZ")
        self.rechaza(fabricar.usdz(()), "vacío")

    def test_demasiadas_entradas(self):
        entradas = [("modelo.usdc", fabricar.USDC_FALSO)]
        entradas += [(f"t/{i}.png", b"") for i in range(modelos_3d.USDZ_MAX_ENTRADAS)]
        self.rechaza(fabricar.usdz(entradas), "el máximo es 512")


class Spec026TiposMime(SimpleTestCase):
    """
    S19: Django sirve .glb y .usdz con su tipo aunque el sistema operativo no los conozca.
    Se prueba sobre una tabla de tipos limpia: `mimetypes.init(files=[])` reutilizaría la que
    ya existe, y en este Fedora /etc/mime.types ya trae los dos (la prueba no probaría nada).
    """

    def test_registra_los_dos_tipos_sobre_una_tabla_limpia(self):
        with mock.patch("mimetypes._db", mimetypes.MimeTypes()):
            self.assertIsNone(mimetypes.guess_type("x.glb")[0])
            self.assertIsNone(mimetypes.guess_type("x.usdz")[0])
            modelos_3d.registrar_tipos_mime()
            self.assertEqual(mimetypes.guess_type("platos/modelos/x.glb")[0], "model/gltf-binary")
            self.assertEqual(mimetypes.guess_type("platos/modelos/x.usdz")[0], "model/vnd.usdz+zip")


class Spec026Archivos(TransactionTestCase):
    """
    S6 y S18, más las restricciones de la tabla. `TransactionTestCase`: el borrado ocurre en
    `on_commit`, y dentro de un `TestCase` nada se confirma de verdad.
    """

    def setUp(self):
        self.medios = Path(tempfile.mkdtemp(prefix="spec026-medios-"))
        self.pendientes = Path(tempfile.mkdtemp(prefix="spec026-pendientes-"))
        self.addCleanup(shutil.rmtree, self.medios, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.pendientes, ignore_errors=True)
        self.enterContext(override_settings(MEDIA_ROOT=self.medios, MODELO_3D_PENDIENTES_ROOT=self.pendientes))
        self.categoria = Categoria.objects.create(nombre="Platos SPEC-026")
        self.plato = self.nuevo_plato("Pollo kiri")

    def nuevo_plato(self, nombre):
        return Plato.objects.create(categoria=self.categoria, nombre=nombre, precio=20000)

    def modelo_completo(self):
        """Un modelo con archivo vigente, USDZ propio, un pendiente y dos retirados en disco."""
        modelo = Modelo3D(plato=self.plato, nombre_original="pollo kiri.glb", estado=Modelo3D.LISTO, tarea="")
        modelo.pendiente.save("pollo kiri.glb", ContentFile(fabricar.glb()), save=False)
        modelo.archivo.save("pollo kiri.glb", ContentFile(fabricar.glb()), save=False)
        modelo.usdz.save("pollo kiri.usdz", ContentFile(fabricar.usdz()), save=False)
        modelo.retirados = [
            {"ruta": default_storage.save(ruta_glb(None, "viejo.glb"), ContentFile(b"glTF")),
             "hasta": "2026-10-28T12:10:00-05:00"},
            {"ruta": default_storage.save(ruta_usdz(None, "viejo.usdz"), ContentFile(b"PK")),
             "hasta": "2026-10-28T12:10:00-05:00"},
        ]
        modelo.save()
        return modelo

    def rutas_en_disco(self, modelo):
        return [Path(modelo.archivo.path), Path(modelo.usdz.path), Path(modelo.pendiente.path),
                *[self.medios / r["ruta"] for r in modelo.retirados]]

    # --- S6: nombres generados y el pendiente fuera de MEDIA_ROOT ----------

    def test_el_nombre_generado_no_es_el_del_cliente(self):
        modelo = self.modelo_completo()
        self.assertRegex(modelo.pendiente.name, r"^[0-9a-f]{32}\.glb$")
        self.assertRegex(modelo.archivo.name, r"^platos/modelos/[0-9a-f]{32}\.glb$")
        self.assertRegex(modelo.usdz.name, r"^platos/modelos/[0-9a-f]{32}\.usdz$")
        self.assertEqual(modelo.nombre_original, "pollo kiri.glb")
        otro = Modelo3D(plato=self.nuevo_plato("Otro"))
        otro.pendiente.save("../../nucleo/settings.py", ContentFile(fabricar.glb()), save=False)
        self.assertRegex(otro.pendiente.name, r"^[0-9a-f]{32}\.glb$")
        self.assertNotEqual(otro.pendiente.name, modelo.pendiente.name)

    def test_el_pendiente_queda_fuera_de_media_root_y_sin_direccion(self):
        modelo = self.modelo_completo()
        pendiente = Path(modelo.pendiente.path)
        self.assertTrue(pendiente.is_file())
        self.assertTrue(pendiente.is_relative_to(self.pendientes))
        self.assertFalse(pendiente.is_relative_to(self.medios))
        self.assertTrue(Path(modelo.archivo.path).is_relative_to(self.medios / "platos" / "modelos"))
        with self.assertRaises(ValueError):
            modelo.pendiente.url

    def test_ningun_archivo_cae_fuera_de_los_temporales(self):
        modelo = self.modelo_completo()
        en_temporales = {p for carpeta in (self.medios, self.pendientes) for p in carpeta.rglob("*") if p.is_file()}
        self.assertEqual(en_temporales, set(self.rutas_en_disco(modelo)))
        for nombre in (modelo.pendiente.name, modelo.archivo.name, modelo.usdz.name):
            self.assertFalse((PENDIENTES_REALES / nombre).exists())
            self.assertFalse((MEDIOS_REALES / nombre).exists())

    def test_lo_validado_se_guarda_entero(self):
        datos = fabricar.glb()
        subido = SimpleUploadedFile("pollo.glb", datos)
        validar_glb(subido)
        modelo = Modelo3D(plato=self.plato)
        modelo.pendiente.save(subido.name, subido)
        self.assertEqual(Path(modelo.pendiente.path).read_bytes(), datos)

    # --- S18: quitar el modelo o borrar el plato borra los archivos ---------

    def test_quitar_el_modelo_borra_sus_archivos_al_confirmar(self):
        modelo = self.modelo_completo()
        rutas = self.rutas_en_disco(modelo)
        with transaction.atomic():
            modelo.delete()
            self.assertTrue(all(r.exists() for r in rutas), "se borró antes de confirmar")
        self.assertEqual([r for r in rutas if r.exists()], [])

    def test_borrar_el_plato_borra_los_archivos_retirados_incluidos(self):
        rutas = self.rutas_en_disco(self.modelo_completo())
        self.plato.delete()
        self.assertFalse(Modelo3D.objects.exists())
        self.assertEqual([r for r in rutas if r.exists()], [])

    def test_si_la_transaccion_se_deshace_los_archivos_quedan(self):
        modelo = self.modelo_completo()
        rutas = self.rutas_en_disco(modelo)
        with self.assertRaises(RuntimeError), transaction.atomic():
            Plato.objects.filter(pk=self.plato.pk).delete()
            raise RuntimeError("se deshace")
        self.assertTrue(Modelo3D.objects.filter(pk=self.plato.pk).exists())
        self.assertTrue(all(r.exists() for r in rutas))

    def test_solo_se_borran_rutas_que_genero_el_sistema(self):
        ajena = self.medios / "platos" / "foto-ajena.jpg"
        ajena.parent.mkdir(parents=True, exist_ok=True)
        ajena.write_bytes(b"jpg")
        modelo = Modelo3D.objects.create(plato=self.plato, estado=Modelo3D.ERROR, tarea="", retirados=[
            {"ruta": "platos/foto-ajena.jpg"}, {"ruta": "../nucleo/settings.py"}, {"ruta": None}, "basura",
        ])
        with self.assertLogs("menu.modelos_3d", "WARNING"):
            modelo.delete()
        self.assertTrue(ajena.exists())

    def test_fuera_de_una_transaccion_borra_en_el_acto(self):
        nombre = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        borrar_al_confirmar(nombre)
        self.assertFalse((self.medios / nombre).exists())

    # --- Las cinco restricciones de la tabla ---------------------------------

    def test_las_restricciones_rechazan_lo_invalido(self):
        archivo = ruta_glb(None, "x.glb")
        casos = {
            "modelo_3d_listo_tiene_archivo": dict(estado="listo", tarea=""),
            "modelo_3d_publicado_tiene_archivo": dict(estado="error", tarea="", publicado=True),
            "modelo_3d_medida_completa": dict(estado="listo", tarea="", archivo=archivo, medida_eje="ancho"),
            "modelo_3d_trabajo_con_tarea": dict(estado="procesando", tarea="", archivo=archivo),
            "modelo_3d_optimizar_con_pendiente": dict(estado="pendiente", tarea="optimizar"),
        }
        medida_mal = {
            "eje sin medida": dict(medida_eje="ancho", medida_cm=None),
            "medida sin eje": dict(medida_eje="", medida_cm=26),
            "medida en cero": dict(medida_eje="fondo", medida_cm=0),
            "medida negativa": dict(medida_eje="alto", medida_cm=-3),
        }
        pruebas = [(nombre, campos) for nombre, campos in casos.items()]
        pruebas += [("modelo_3d_medida_completa", dict(estado="listo", tarea="", archivo=archivo, **campos))
                    for campos in medida_mal.values()]
        for i, (restriccion, campos) in enumerate(pruebas):
            with self.subTest(restriccion=restriccion, campos=campos):
                plato = self.nuevo_plato(f"Restricción {i}")
                with self.assertRaisesMessage(IntegrityError, restriccion), transaction.atomic():
                    Modelo3D.objects.create(plato=plato, **campos)

    def test_las_restricciones_dejan_pasar_lo_valido(self):
        archivo = ruta_glb(None, "x.glb")
        validos = [
            dict(pendiente="a" * 32 + ".glb"),  # recién subido: en cola para optimizar
            dict(estado="procesando", tarea="optimizar", pendiente="b" * 32 + ".glb"),
            dict(estado="listo", tarea="", archivo=archivo, publicado=True, medida_eje="ancho", medida_cm=26),
            dict(estado="pendiente", tarea="escalar", archivo=archivo, publicado=True),  # reescalar sin pendiente
            dict(estado="error", tarea="", error="El proceso tardó más de 5 minutos"),  # sin archivo ni pendiente
            dict(estado="error", tarea="", archivo=archivo, publicado=True),  # el vigente sigue publicado (S13)
        ]
        for i, campos in enumerate(validos):
            with self.subTest(campos=campos):
                Modelo3D.objects.create(plato=self.nuevo_plato(f"Válido {i}"), **campos)
        self.assertEqual(Modelo3D.objects.count(), len(validos))

    def test_una_actualizacion_tampoco_salta_las_restricciones(self):
        Modelo3D.objects.create(plato=self.plato, pendiente="c" * 32 + ".glb")
        with self.assertRaisesMessage(IntegrityError, "modelo_3d_optimizar_con_pendiente"), transaction.atomic():
            Modelo3D.objects.filter(pk=self.plato.pk).update(pendiente="")


# --- Etapa 2: procesamiento en el servidor ------------------------------------


class BaseProcesamiento(TransactionTestCase):
    """
    El procesador con el Node falso (`pruebas_3d/procesador_falso.py`), carpetas temporales para
    medios, pendientes, latido, candado y temporales del proceso. `TransactionTestCase`: el
    procesador hace sus propias transacciones y borra con `on_commit`.
    """

    def setUp(self):
        raiz = Path(tempfile.mkdtemp(prefix="spec026-proceso-"))
        self.addCleanup(shutil.rmtree, raiz, ignore_errors=True)
        self.medios, self.pendientes, self.temporales = raiz / "medios", raiz / "pendientes", raiz / "temporales"
        for carpeta in (self.medios, self.pendientes, self.temporales):
            carpeta.mkdir()
        self.latido = raiz / "latido-procesador"
        self.enterContext(override_settings(
            MEDIA_ROOT=self.medios, MODELO_3D_PENDIENTES_ROOT=self.pendientes,
            MODELO_3D_LATIDO=self.latido, MODELO_3D_CANDADO=raiz / "procesar_modelos_3d.lock",
            FILE_UPLOAD_TEMP_DIR=self.temporales,
            MODELO_3D_NODE=sys.executable, MODELO_3D_SCRIPT=PROCESADOR_FALSO,
        ))
        # Sin esto, los avisos del procesador saldrían por stderr en medio de las pruebas.
        registro = logging.getLogger("menu.modelos_3d")
        silencio = logging.NullHandler()
        registro.addHandler(silencio)
        self.addCleanup(registro.removeHandler, silencio)
        self.categoria = Categoria.objects.create(nombre="Platos SPEC-026 etapa 2")
        self.plato = self.nuevo_plato("Pollo kiri")

    def nuevo_plato(self, nombre):
        return Plato.objects.create(categoria=self.categoria, nombre=nombre, precio=20000)

    def subir(self, plato=None, modo="ok", medidas=None):
        """Lo que hará la API (etapa 3) con un GLB ya revisado: encolarlo."""
        archivo = ContentFile(fabricar.glb_falso(modo, medidas), name="pollo kiri.glb")
        return encolar_archivo_nuevo(plato or self.plato, archivo)

    def con_vigente(self, plato=None, *, publicado=True, modo="ok", medidas=None, usdz=False):
        """Un modelo listo, con su archivo vigente (y el USDZ propio, si se pide)."""
        modelo = Modelo3D(
            plato=plato or self.plato, estado=Modelo3D.LISTO, tarea="", nombre_original="vigente.glb",
            ancho_cm=Decimal("26.4"), fondo_cm=Decimal("25.9"), alto_cm=Decimal("7.2"),
        )
        medidas = medidas or {"ancho": 26.4, "fondo": 25.9, "alto": 7.2}
        modelo.archivo.save("vigente.glb", ContentFile(fabricar.glb_falso(modo, medidas)), save=False)
        if usdz:
            modelo.usdz.save("propio.usdz", ContentFile(fabricar.usdz()), save=False)
        modelo.publicado = publicado
        modelo.save()
        return modelo

    def procesar_siguiente(self):
        modelo = reclamar_siguiente()
        self.assertIsNotNone(modelo, "no había nada en la cola")
        return procesar(modelo)

    def en_disco(self, carpeta):
        return {str(p.relative_to(carpeta)) for p in carpeta.rglob("*") if p.is_file()}

    def sin_temporales(self):
        self.assertEqual(list(self.temporales.iterdir()), [], "quedó un temporal del proceso")

    @contextmanager
    def durante_el_proceso(self, accion, antes=False):
        """Corre `accion` mientras el optimizador trabaja: antes o después de que termine."""
        original = modelos_3d.ejecutar_procesador

        def envoltura(*args, **kwargs):
            if antes:
                accion()
            respuesta = original(*args, **kwargs)
            if not antes:
                accion()
            return respuesta

        with mock.patch.object(modelos_3d, "ejecutar_procesador", side_effect=envoltura):
            yield


class Spec026Procesamiento(BaseProcesamiento):
    """S6, S8–S10, S12–S15, S21, S23 y S24, con el procesador falso."""

    # --- Del pendiente a listo -------------------------------------------------

    def test_un_pendiente_pasa_a_listo_con_medidas_y_se_borra_el_pendiente(self):
        modelo = self.subir()
        pendiente = Path(modelo.pendiente.path)
        self.assertTrue(pendiente.is_file())
        self.assertEqual((modelo.estado, modelo.tarea, modelo.nombre_original), ("pendiente", "optimizar", "pollo kiri.glb"))

        self.assertTrue(self.procesar_siguiente())
        modelo.refresh_from_db()
        self.assertEqual((modelo.estado, modelo.tarea, modelo.error, modelo.intentos), ("listo", "", "", 1))
        self.assertRegex(modelo.archivo.name, r"^platos/modelos/[0-9a-f]{32}\.glb$")
        self.assertEqual(
            (modelo.ancho_cm, modelo.fondo_cm, modelo.alto_cm), (Decimal("26.4"), Decimal("25.9"), Decimal("7.2")))
        self.assertEqual(modelo.triangulos, 1)
        self.assertEqual(modelo.peso, Path(modelo.archivo.path).stat().st_size)
        self.assertIsNone(modelo.textura_px)
        self.assertEqual(modelo.avisos, ["Procesado por el procesador falso (optimizar)."])
        self.assertFalse(modelo.publicado)
        self.assertIsNone(modelo.procesando_desde)
        # S6: el subido se borró al terminar, y solo queda el optimizado.
        self.assertEqual(modelo.pendiente.name, "")
        self.assertFalse(pendiente.exists())
        self.assertEqual(self.en_disco(self.pendientes), set())
        self.assertEqual(self.en_disco(self.medios), {modelo.archivo.name})
        validar_glb(modelo.archivo.path)
        self.sin_temporales()

    def test_cola_vacia(self):
        self.assertIsNone(reclamar_siguiente())

    def test_la_cola_toma_el_mas_viejo_y_no_toca_lo_ya_reclamado(self):
        primero = self.subir()
        segundo = self.subir(self.nuevo_plato("Ajiaco"))
        self.assertEqual(reclamar_siguiente().pk, primero.pk)
        self.assertEqual(reclamar_siguiente().pk, segundo.pk)
        self.assertIsNone(reclamar_siguiente())

    # --- S13 y S24: los fallos ---------------------------------------------------

    def test_un_fallo_del_procesador_deja_error_con_motivo_y_borra_el_pendiente(self):
        casos = {
            "error": "El modelo usa texturas KTX2",
            "lento": "El proceso tardó más de 2 segundos",
            "basura": "El archivo optimizado salió dañado",
            "mudo": "El procesador falló sin dar un motivo",
        }
        for modo, motivo in casos.items():
            with self.subTest(modo=modo), self.settings(MODELO_3D_TIEMPO_MAXIMO_S=2):
                modelo = self.subir(self.nuevo_plato(f"Plato {modo}"), modo=modo)
                pendiente = Path(modelo.pendiente.path)
                self.assertFalse(self.procesar_siguiente())
                modelo.refresh_from_db()
                self.assertEqual((modelo.estado, modelo.tarea), ("error", ""))
                self.assertIn(motivo, modelo.error)
                self.assertEqual(modelo.pendiente.name, "")
                self.assertFalse(pendiente.exists())
                self.assertEqual(self.en_disco(self.medios), set(), "quedó un archivo optimizado")
                self.sin_temporales()

    def test_un_fallo_sin_respuesta_registra_el_stderr_recortado(self):
        self.subir(modo="mudo")
        with self.assertLogs("menu.modelos_3d", "ERROR") as registro:
            self.procesar_siguiente()
        mensaje = next(m for m in registro.output if "stderr" in m)
        self.assertIn("detalle", mensaje)
        self.assertLess(len(mensaje), modelos_3d.STDERR_MAXIMO + 200)

    def test_sin_node_el_trabajo_queda_en_error(self):
        with self.settings(MODELO_3D_NODE="node-que-no-existe-spec026"):
            self.assertIsNone(binario_node())
            modelo = self.subir()
            self.assertFalse(self.procesar_siguiente())
        modelo.refresh_from_db()
        self.assertEqual(modelo.estado, "error")
        self.assertIn("No se encontró Node en el servidor", modelo.error)

    def test_un_pendiente_que_no_existe_queda_en_error_y_la_cola_sigue(self):
        perdido = self.subir()
        Path(perdido.pendiente.path).unlink()
        otro = self.subir(self.nuevo_plato("Ajiaco"))
        self.assertEqual(reclamar_siguiente().pk, otro.pk)
        perdido.refresh_from_db()
        self.assertEqual((perdido.estado, perdido.tarea, perdido.pendiente.name), ("error", "", ""))
        self.assertEqual(perdido.error, "El archivo subido se perdió; súbelo de nuevo.")

    def test_dos_subidas_seguidas_dejan_un_solo_pendiente(self):
        primero = self.subir()
        segundo = self.subir()
        self.assertNotEqual(primero.pendiente.name, segundo.pendiente.name)
        self.assertNotEqual(primero.trabajo, segundo.trabajo)
        self.assertEqual(self.en_disco(self.pendientes), {segundo.pendiente.name})
        self.assertEqual(Modelo3D.objects.count(), 1)

    # --- S12: reemplazar un modelo publicado -----------------------------------

    def test_un_reemplazo_no_toca_el_vigente_hasta_quedar_listo_y_entonces_despublica(self):
        vigente = self.con_vigente(publicado=True)
        anterior = vigente.archivo.name
        self.subir()
        vigente.refresh_from_db()
        self.assertEqual((vigente.archivo.name, vigente.publicado, vigente.estado), (anterior, True, "pendiente"))

        vistos = []

        def mirar():
            fila = Modelo3D.objects.get(pk=self.plato.pk)
            vistos.append((fila.estado, fila.archivo.name, fila.publicado))

        with self.durante_el_proceso(mirar):
            self.assertTrue(self.procesar_siguiente())
        self.assertEqual(vistos, [("procesando", anterior, True)])

        vigente.refresh_from_db()
        self.assertNotEqual(vigente.archivo.name, anterior)
        self.assertFalse(vigente.publicado)
        self.assertEqual([r["ruta"] for r in vigente.retirados], [anterior])
        hasta = datetime.fromisoformat(vigente.retirados[0]["hasta"])
        self.assertAlmostEqual((hasta - timezone.now()).total_seconds(), settings.MODELO_3D_GRACIA_S, delta=30)
        self.assertTrue((self.medios / anterior).is_file(), "el anterior se borró antes de la gracia (S21)")

    def test_si_el_reemplazo_falla_el_anterior_sigue_vigente_y_publicado(self):
        vigente = self.con_vigente(publicado=True)
        anterior = vigente.archivo.name
        self.subir(modo="error")
        self.assertFalse(self.procesar_siguiente())
        vigente.refresh_from_db()
        self.assertEqual((vigente.estado, vigente.archivo.name, vigente.publicado), ("error", anterior, True))
        self.assertEqual(vigente.ancho_cm, Decimal("26.4"))
        self.assertEqual(vigente.retirados, [])
        self.assertEqual(self.en_disco(self.medios), {anterior})

    # --- S14: un resultado viejo no pisa nada ----------------------------------

    def test_una_subida_nueva_mientras_se_procesa_descarta_el_resultado_viejo(self):
        viejo = self.subir()
        with self.durante_el_proceso(self.subir):
            self.assertFalse(self.procesar_siguiente())
        fila = Modelo3D.objects.get(pk=self.plato.pk)
        self.assertNotEqual(fila.trabajo, viejo.trabajo)
        self.assertEqual((fila.estado, fila.tarea, fila.archivo.name), ("pendiente", "optimizar", ""))
        self.assertEqual(self.en_disco(self.medios), set(), "se guardó el resultado viejo")
        self.assertEqual(self.en_disco(self.pendientes), {fila.pendiente.name})
        self.sin_temporales()
        # El trabajo nuevo sí se procesa.
        self.assertTrue(self.procesar_siguiente())

    def test_un_error_viejo_tampoco_pisa_la_subida_nueva(self):
        self.subir(modo="error")
        with self.durante_el_proceso(self.subir, antes=True):
            self.assertFalse(self.procesar_siguiente())
        fila = Modelo3D.objects.get(pk=self.plato.pk)
        self.assertEqual((fila.estado, fila.error), ("pendiente", ""))
        self.assertTrue(Path(fila.pendiente.path).is_file())

    def test_quitar_el_modelo_mientras_se_procesa_descarta_el_resultado(self):
        self.subir()
        with self.durante_el_proceso(lambda: Modelo3D.objects.filter(pk=self.plato.pk).delete()):
            self.assertFalse(self.procesar_siguiente())
        self.assertFalse(Modelo3D.objects.exists())
        self.assertEqual(self.en_disco(self.medios), set())
        self.assertEqual(self.en_disco(self.pendientes), set())
        self.sin_temporales()

    def test_si_falla_la_transaccion_el_archivo_nuevo_se_borra(self):
        self.subir()
        modelo = reclamar_siguiente()
        salida = self.temporales / "salida.glb"
        salida.write_bytes(fabricar.glb())
        resultado = Resultado(
            medidas={"ancho": Decimal("26.4"), "fondo": Decimal("25.9"), "alto": Decimal("7.2")},
            avisos=[], info=validar_glb(salida),
        )
        with mock.patch.object(Modelo3D, "save", side_effect=RuntimeError("la base se cayó")), \
                self.assertRaises(RuntimeError):
            aplicar_resultado(modelo, salida, resultado)
        self.assertEqual(self.en_disco(self.medios), set())
        modelo.refresh_from_db()
        self.assertEqual((modelo.estado, modelo.archivo.name), ("procesando", ""))

    # --- S15: trabajos abandonados -----------------------------------------------

    def envejecer(self, modelo):
        hace = timezone.now() - timedelta(seconds=settings.MODELO_3D_TIEMPO_MAXIMO_S + 61)
        Modelo3D.objects.filter(pk=modelo.pk).update(procesando_desde=hace)

    def test_un_trabajo_abandonado_se_reintenta_una_vez_y_a_la_segunda_queda_en_error(self):
        modelo = self.subir()
        pendiente = Path(modelo.pendiente.path)
        reciente = self.subir(self.nuevo_plato("Ajiaco"))

        self.envejecer(reclamar_siguiente())
        reclamar_siguiente()  # el del ajiaco: procesando, pero reciente
        self.assertEqual(devolver_abandonados(), (1, 0))
        modelo.refresh_from_db()
        self.assertEqual((modelo.estado, modelo.intentos, modelo.procesando_desde), ("pendiente", 1, None))
        self.assertEqual(Modelo3D.objects.get(pk=reciente.pk).estado, "procesando")

        self.assertEqual(reclamar_siguiente().pk, modelo.pk)
        self.envejecer(modelo)
        self.assertEqual(devolver_abandonados(), (0, 1))
        modelo.refresh_from_db()
        self.assertEqual((modelo.estado, modelo.tarea, modelo.intentos), ("error", "", 2))
        self.assertEqual(modelo.error, "El proceso se interrumpió dos veces; sube el archivo de nuevo.")
        self.assertFalse(pendiente.exists())

    def test_un_reescalado_abandonado_dos_veces_pide_aplicar_la_medida_otra_vez(self):
        vigente = self.con_vigente()
        encolar_reescalado(vigente, "ancho", 26)
        for _ in range(2):
            self.envejecer(reclamar_siguiente())
            devolver_abandonados()
        vigente.refresh_from_db()
        self.assertEqual(vigente.error, "El proceso se interrumpió dos veces; vuelve a aplicar la medida.")
        self.assertTrue(vigente.publicado)

    # --- S9, S10 y S21: reescalar --------------------------------------------------

    def test_reescalar_genera_otro_archivo_quita_el_usdz_y_lo_anterior_vive_la_gracia(self):
        vigente = self.con_vigente(publicado=True, usdz=True, medidas={"ancho": 20, "fondo": 30, "alto": 10})
        anterior, usdz = vigente.archivo.name, vigente.usdz.name
        encolar_reescalado(vigente, "ancho", 26)
        vigente.refresh_from_db()
        self.assertEqual((vigente.estado, vigente.tarea, vigente.medida_eje), ("pendiente", "escalar", "ancho"))
        self.assertEqual((vigente.archivo.name, vigente.publicado), (anterior, True))

        self.assertTrue(self.procesar_siguiente())
        vigente.refresh_from_db()
        self.assertRegex(vigente.archivo.name, r"^platos/modelos/[0-9a-f]{32}\.glb$")
        self.assertNotEqual(vigente.archivo.name, anterior)
        self.assertEqual(
            (vigente.ancho_cm, vigente.fondo_cm, vigente.alto_cm), (Decimal("26.0"), Decimal("39.0"), Decimal("13.0")))
        self.assertEqual((vigente.medida_eje, vigente.medida_cm), ("ancho", Decimal("26.0")))
        self.assertTrue(vigente.publicado, "reescalar no despublica (pregunta 19)")
        self.assertEqual(vigente.usdz.name, "", "el USDZ propio se quita (S10)")
        self.assertEqual({r["ruta"] for r in vigente.retirados}, {anterior, usdz})
        self.assertTrue((self.medios / anterior).is_file() and (self.medios / usdz).is_file())

        # S21: dentro de la gracia siguen; pasada, se borran y salen de la lista.
        self.assertEqual(retirar_vencidos(), 0)
        self.assertTrue((self.medios / anterior).is_file())
        despues = timezone.now() + timedelta(seconds=settings.MODELO_3D_GRACIA_S + 1)
        self.assertEqual(retirar_vencidos(despues), 2)
        vigente.refresh_from_db()
        self.assertEqual(vigente.retirados, [])
        self.assertEqual(self.en_disco(self.medios), {vigente.archivo.name})

    def test_un_reemplazo_tambien_quita_el_usdz_y_la_correccion_de_medida(self):
        vigente = self.con_vigente(usdz=True)
        Modelo3D.objects.filter(pk=vigente.pk).update(medida_eje="ancho", medida_cm=Decimal("26"))
        usdz = vigente.usdz.name
        self.subir()
        self.assertTrue(self.procesar_siguiente())
        vigente.refresh_from_db()
        self.assertEqual((vigente.usdz.name, vigente.medida_eje, vigente.medida_cm), ("", "", None))
        self.assertIn(usdz, {r["ruta"] for r in vigente.retirados})

    def test_un_reescalado_fallido_deja_el_anterior_vigente_y_publicado(self):
        vigente = self.con_vigente(publicado=True, modo="error")
        anterior = vigente.archivo.name
        encolar_reescalado(vigente, "fondo", 30)
        self.assertFalse(self.procesar_siguiente())
        vigente.refresh_from_db()
        self.assertEqual((vigente.estado, vigente.tarea, vigente.archivo.name), ("error", "", anterior))
        self.assertTrue(vigente.publicado)
        self.assertEqual(vigente.ancho_cm, Decimal("26.4"))
        # La medida queda para intentarlo de nuevo (spec §6, «Error al reescalar»).
        self.assertEqual((vigente.medida_eje, vigente.medida_cm), ("fondo", Decimal("30.0")))
        self.assertEqual(vigente.retirados, [])

    def test_reescalar_exige_archivo_vigente_y_ningun_trabajo_en_curso(self):
        with self.assertRaises(ValueError):
            encolar_reescalado(self.subir(), "ancho", 26)
        Modelo3D.objects.all().delete()
        sin_archivo = Modelo3D.objects.create(plato=self.plato, estado="error", tarea="")
        with self.assertRaises(ValueError):
            encolar_reescalado(sin_archivo, "ancho", 26)

    def test_retirados_con_fechas_rotas_se_borran(self):
        vigente = self.con_vigente()
        viejo = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        Modelo3D.objects.filter(pk=vigente.pk).update(retirados=[{"ruta": viejo, "hasta": "no es fecha"}, "basura"])
        self.assertEqual(retirar_vencidos(), 2)
        self.assertFalse((self.medios / viejo).exists())

    # --- Huérfanos -------------------------------------------------------------

    def test_el_barrido_borra_solo_huerfanos_del_sistema_de_mas_de_una_hora(self):
        vigente = self.con_vigente(usdz=True)
        retirado = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        Modelo3D.objects.filter(pk=vigente.pk).update(retirados=[{"ruta": retirado, "hasta": "2999-01-01T00:00:00+00:00"}])
        pendiente_en_uso = self.subir(self.nuevo_plato("Ajiaco")).pendiente.name
        huerfano = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        huerfano_usdz = default_storage.save(ruta_usdz(None, "x.usdz"), ContentFile(b"PK"))
        huerfano_reciente = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        pendiente_huerfano = ruta_pendiente(None, "x.glb")
        (self.pendientes / pendiente_huerfano).write_bytes(b"glTF")
        ajeno = self.medios / "platos" / "modelos" / "leeme.txt"
        ajeno.write_text("no lo generó el sistema")

        hace_dos_horas = time.time() - 2 * 60 * 60
        for ruta in [*self.medios.rglob("*"), *self.pendientes.rglob("*")]:
            if ruta.is_file() and ruta.name != Path(huerfano_reciente).name:
                os.utime(ruta, (hace_dos_horas, hace_dos_horas))

        self.assertEqual(barrer_huerfanos(), 3)
        self.assertEqual(self.en_disco(self.medios), {
            vigente.archivo.name, vigente.usdz.name, retirado, huerfano_reciente, "platos/modelos/leeme.txt"})
        self.assertEqual(self.en_disco(self.pendientes), {pendiente_en_uso})

    # --- El subproceso -----------------------------------------------------------

    def test_el_optimizador_corre_sin_shell_con_un_entorno_minimo_y_tiempo_maximo(self):
        entrada = self.temporales / "entrada.glb"
        entrada.write_bytes(fabricar.glb_falso("entorno"))
        salida = self.temporales / "salida.glb"
        respuesta = ejecutar_procesador(["optimizar", "--entrada", entrada, "--salida", salida])
        entorno = respuesta["entorno"]
        self.assertEqual(entorno["argv"], ["optimizar", "--entrada", str(entrada), "--salida", str(salida)])
        # Python agrega LC_CTYPE por su cuenta cuando el entorno no trae idioma (PEP 538).
        variables = {k: v for k, v in entorno["env"].items() if k != "LC_CTYPE"}
        self.assertEqual(variables, {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": entorno["cwd"],
            "NODE_OPTIONS": f"--max-old-space-size={settings.MODELO_3D_MEMORIA_MB}",
        })
        self.assertTrue(Path(entorno["cwd"]).is_relative_to(self.temporales))
        self.assertEqual(list(self.temporales.glob("spec026-*")), [], "quedó la carpeta del proceso")

    def test_un_optimizador_muerto_por_una_senal(self):
        """Sin detención pedida, lo mató la memoria (MemoryMax); con ella, se retoma después."""
        muerto = subprocess.CompletedProcess([], -9, stdout="", stderr="Killed")
        argumentos = ["optimizar", "--entrada", "x.glb", "--salida", "y.glb"]
        with mock.patch.object(modelos_3d.subprocess, "run", return_value=muerto):
            with self.assertRaisesMessage(modelos_3d.ErrorProcesamiento, "posiblemente por falta de memoria"):
                ejecutar_procesador(argumentos)
            modelos_3d.pedir_detencion()
            self.addCleanup(modelos_3d.reanudar)
            with self.assertRaises(modelos_3d.TrabajoInterrumpido):
                ejecutar_procesador(argumentos)

    def test_binario_node_da_una_ruta_absoluta_con_el_path_del_proceso(self):
        ejecutable = Path(sys.executable)
        with mock.patch.dict(os.environ, {"PATH": str(ejecutable.parent)}), \
                self.settings(MODELO_3D_NODE=ejecutable.name):
            ruta = binario_node()
        self.assertTrue(os.path.isabs(ruta))
        self.assertEqual(Path(ruta), ejecutable.parent / ejecutable.name)

    # --- S23: el latido ----------------------------------------------------------

    def test_procesador_activo_sigue_al_latido(self):
        self.assertFalse(procesador_activo(), "sin latido no hay procesador")
        tocar_latido()
        self.assertTrue(procesador_activo())
        hace = time.time() - 31
        os.utime(self.latido, (hace, hace))
        self.assertFalse(procesador_activo(), "con el latido viejo y nada procesando, está detenido")
        with self.settings(MODELO_3D_INTERVALO_S=20):
            self.assertTrue(procesador_activo(), "con un intervalo largo, el umbral es 3 × el intervalo")

    def test_un_trabajo_largo_no_apaga_el_latido_y_uno_caido_si(self):
        """Mientras procesa, el bucle no late: lo hace un hilo. Si el proceso muere, se nota en 30 s."""
        modelo = self.subir()
        reclamar_siguiente()
        hace = time.time() - 31
        tocar_latido()
        os.utime(self.latido, (hace, hace))
        with self.settings(MODELO_3D_INTERVALO_S=1), latiendo():
            time.sleep(1.5)
            self.assertTrue(procesador_activo())
        # Ya sin el hilo (el procesador murió), y aunque la fila siga «procesando»:
        os.utime(self.latido, (hace, hace))
        self.assertEqual(Modelo3D.objects.get(pk=modelo.pk).estado, "procesando")
        self.assertFalse(procesador_activo())

    def test_el_candado_da_un_solo_turno(self):
        ruta = settings.MODELO_3D_CANDADO
        with candado(ruta) as primero, candado(ruta) as segundo:
            self.assertEqual((primero, segundo), (True, False))
        with candado(ruta) as despues:
            self.assertTrue(despues)


class Spec026ComandoProcesador(BaseProcesamiento):
    """`manage.py procesar_modelos_3d` y sus cuatro modos."""

    def comando(self, *argumentos):
        salida = StringIO()
        call_command("procesar_modelos_3d", *argumentos, stdout=salida)
        return salida.getvalue()

    def test_pendientes_procesa_toda_la_cola_y_termina(self):
        primero, segundo = self.subir(), self.subir(self.nuevo_plato("Ajiaco"))
        salida = self.comando("--pendientes")
        self.assertIn("Trabajos procesados: 2.", salida)
        self.assertIn("procesador de modelos 3D con Python", salida)  # la versión del «Node» falso
        for modelo in (primero, segundo):
            modelo.refresh_from_db()
            self.assertEqual(modelo.estado, "listo")
        self.assertFalse(self.latido.exists(), "un pase suelto no late")

    def test_plato_procesa_solo_ese(self):
        primero, segundo = self.subir(), self.subir(self.nuevo_plato("Ajiaco"))
        self.comando("--plato", str(segundo.pk))
        self.assertEqual(Modelo3D.objects.get(pk=primero.pk).estado, "pendiente")
        self.assertEqual(Modelo3D.objects.get(pk=segundo.pk).estado, "listo")
        self.assertIn("no tiene un trabajo en cola", self.comando("--plato", "999999"))

    def test_con_el_turno_tomado_no_procesa(self):
        modelo = self.subir()
        with candado(settings.MODELO_3D_CANDADO):
            self.assertIn("Otro procesador tiene el turno", self.comando("--pendientes"))
        modelo.refresh_from_db()
        self.assertEqual(modelo.estado, "pendiente")

    def test_limpiar_borra_retirados_vencidos_y_huerfanos(self):
        vigente = self.con_vigente()
        viejo = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        Modelo3D.objects.filter(pk=vigente.pk).update(retirados=[{"ruta": viejo, "hasta": "2000-01-01T00:00:00+00:00"}])
        huerfano = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        hace = time.time() - 2 * 60 * 60
        os.utime(self.medios / huerfano, (hace, hace))
        self.assertIn("vencidos borrados: 1. Huérfanos borrados: 1.", self.comando("--limpiar"))
        self.assertEqual(self.en_disco(self.medios), {vigente.archivo.name})

    def test_esperar_late_procesa_la_cola_y_sale_al_pedir_la_detencion(self):
        primero, segundo = self.subir(), self.subir(self.nuevo_plato("Ajiaco"))
        hechos = []

        def procesar_y_contar(modelo):
            resultado = procesar(modelo)
            hechos.append(modelo.pk)
            if len(hechos) == 2:
                modelos_3d.pedir_detencion()
            return resultado

        self.addCleanup(modelos_3d.reanudar)
        with mock.patch("menu.management.commands.procesar_modelos_3d.procesar", side_effect=procesar_y_contar):
            salida = self.comando("--esperar")
        self.assertEqual(hechos, [primero.pk, segundo.pk])
        self.assertIn("procesador detenido", salida)
        self.assertTrue(procesador_activo(), "el bucle tocó el latido")
        for modelo in (primero, segundo):
            modelo.refresh_from_db()
            self.assertEqual(modelo.estado, "listo")

    def test_un_trabajo_interrumpido_al_detener_queda_para_retomarlo(self):
        modelo = self.subir()
        reclamado = reclamar_siguiente()
        modelos_3d.pedir_detencion()
        self.addCleanup(modelos_3d.reanudar)
        with mock.patch.object(modelos_3d, "ejecutar_procesador", side_effect=modelos_3d.TrabajoInterrumpido):
            self.assertFalse(procesar(reclamado))
        modelo.refresh_from_db()
        self.assertEqual((modelo.estado, modelo.error), ("procesando", ""))
        self.assertTrue(Path(modelo.pendiente.path).is_file())


@skipUnless(binario_node() and NODE_MODULES.is_dir(), "sin Node o sin `npm ci` en backend/herramientas/modelos3d")
class Spec026ProcesadorReal(BaseProcesamiento):
    """El optimizador de verdad (Node y gltf-transform) sobre un GLB fabricado, de punta a punta."""

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(MODELO_3D_NODE=NODE_REAL, MODELO_3D_SCRIPT=SCRIPT_REAL))

    def test_optimizar_medir_y_reescalar_una_caja(self):
        gltf, binario = fabricar.caja(x=0.2, y=0.1, z=0.3)
        modelo = encolar_archivo_nuevo(self.plato, ContentFile(fabricar.glb(gltf, binario), name="caja.glb"))
        self.assertTrue(self.procesar_siguiente(), Modelo3D.objects.get(pk=modelo.pk).error)
        modelo.refresh_from_db()
        # S8: X = 20, Y = 10 y Z = 30 cm se informa como ancho 20 × fondo 30 × alto 10.
        self.assertEqual((modelo.ancho_cm, modelo.fondo_cm, modelo.alto_cm), (Decimal("20.0"), Decimal("30.0"), Decimal("10.0")))
        self.assertEqual(modelo.triangulos, 12)
        self.assertIn("El modelo no es redondo o algo sobresale: mide la parte más ancha.", modelo.avisos)
        info = validar_glb(modelo.archivo.path)
        self.assertEqual(set(info.extensiones_usadas), set())
        self.assertEqual(self.en_disco(self.pendientes), set())

        encolar_reescalado(modelo, "ancho", 26)
        self.assertTrue(self.procesar_siguiente(), Modelo3D.objects.get(pk=modelo.pk).error)
        modelo.refresh_from_db()
        self.assertEqual((modelo.ancho_cm, modelo.fondo_cm, modelo.alto_cm), (Decimal("26.0"), Decimal("39.0"), Decimal("13.0")))
        self.sin_temporales()

    def test_un_archivo_con_uri_externa_queda_en_error(self):
        gltf, binario = fabricar.caja()
        gltf["images"] = [{"uri": "../../../../etc/passwd"}]
        encolar_archivo_nuevo(self.plato, ContentFile(fabricar.glb(gltf, binario), name="malo.glb"))
        self.assertFalse(self.procesar_siguiente())
        self.assertIn("archivos externos", Modelo3D.objects.get(pk=self.plato.pk).error)


# --- Etapa 3: la API ------------------------------------------------------------

CLAVE_INTERRUPTOR = "realidad-aumentada-activa"
URL_MODELO = r"^http://testserver/media/platos/modelos/[0-9a-f]{32}\.glb$"
URL_USDZ = r"^http://testserver/media/platos/modelos/[0-9a-f]{32}\.usdz$"


class BaseApi(BaseProcesamiento):
    """
    Lo de `BaseProcesamiento` (carpetas temporales y el procesador falso), más un usuario por
    rol, el interruptor general en Sí y atajos para la API. La configuración se cachea en
    memoria de proceso, y vaciar la base entre pruebas no dispara la señal que la invalida: por
    eso `cache.clear()`, como `BasePromociones` (menu/tests.py).
    """

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = con_rol(User.objects.create_user("spec026_admin", password="x"), "admin")
        self.roles = {}
        for rol in ("mesero", "cajero", "cocina"):
            usuario = User.objects.create_user(f"spec026_{rol}", password="x")
            usuario.groups.add(Group.objects.get_or_create(name=rol)[0])
            self.roles[rol] = usuario
        self.interruptor(True)

    def interruptor(self, encendido):
        """Con `save()`: su señal vacía la caché de la configuración, como al tocarlo en el panel."""
        Parametro.objects.update_or_create(clave=CLAVE_INTERRUPTOR, defaults={
            "etiqueta": "Realidad aumentada en el menú", "grupo": Parametro.GRUPO_REALIDAD_AUMENTADA,
            "tipo": Parametro.BOOLEANO, "valor": "si" if encendido else "no",
        })

    def api(self, usuario=None):
        cliente = APIClient()
        if usuario is not None:
            cliente.force_authenticate(usuario)
        return cliente

    def url(self, plato=None, accion=""):
        return f"/api/platos/{(plato or self.plato).pk}/modelo-3d/{accion}"

    def glb_subido(self, modo="ok", medidas=None, nombre="pollo kiri.glb", datos=None):
        datos = datos if datos is not None else fabricar.glb_falso(modo, medidas)
        return SimpleUploadedFile(nombre, datos, content_type="model/gltf-binary")

    def usdz_subido(self, datos=None):
        datos = datos if datos is not None else fabricar.usdz()
        return SimpleUploadedFile("propio.usdz", datos, content_type="model/vnd.usdz+zip")

    def subir_por_api(self, plato=None, archivo=None, **extra):
        return self.api(self.admin).post(
            self.url(plato), {"archivo": archivo or self.glb_subido()}, format="multipart", **extra)

    def subir_usdz(self, plato=None, archivo=None, confirmado="true", **extra):
        datos = {"archivo": archivo or self.usdz_subido()}
        if confirmado is not None:
            datos["confirmado"] = confirmado
        return self.api(self.admin).post(self.url(plato, "usdz/"), datos, format="multipart", **extra)

    def medida(self, eje="ancho", cm=26, plato=None):
        return self.api(self.admin).post(self.url(plato, "medida/"), {"eje": eje, "cm": cm}, format="json")

    def publicar(self, publicado=True, plato=None):
        return self.api(self.admin).patch(self.url(plato), {"publicado": publicado}, format="json")

    def estado(self, plato=None):
        respuesta = self.api(self.admin).get(self.url(plato))
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()

    def platos(self, usuario=None, **params):
        respuesta = self.api(usuario).get("/api/platos/", {"page_size": 200, **params})
        self.assertEqual(respuesta.status_code, 200)
        return {p["id"]: p for p in respuesta.json()["results"]}

    def publico(self, plato=None):
        """Lo que entrega la API pública de un plato (lo que ve el cliente)."""
        return self.platos()[(plato or self.plato).pk]

    def nueva_promo(self):
        """Una promoción vigente: sale en el menú público (SPEC-023)."""
        return Plato.objects.create(
            tipo=Plato.PROMOCION, nombre="Combo 3D", precio=30000,
            vigente_desde=timezone.localdate() - timedelta(days=1),
        )

    def detalle(self, respuesta, codigo):
        self.assertEqual(respuesta.status_code, codigo, respuesta.content)
        return respuesta.json()["detalle"]


class Spec026PermisosApi(BaseApi):
    """S1: solo el administrador sube, reescala, publica o quita un modelo, también desde la API."""

    ACCIONES = [
        ("get", ""), ("post", ""), ("patch", ""), ("delete", ""),
        ("post", "medida/"), ("post", "usdz/"), ("delete", "usdz/"),
    ]

    def peticion(self, usuario, metodo, accion):
        cliente, url = self.api(usuario), self.url(accion=accion)
        match metodo, accion:
            case "post", "":
                return cliente.post(url, {"archivo": self.glb_subido()}, format="multipart")
            case "post", "usdz/":
                return cliente.post(url, {"archivo": self.usdz_subido(), "confirmado": "true"}, format="multipart")
            case "post", "medida/":
                return cliente.post(url, {"eje": "ancho", "cm": 26}, format="json")
            case "patch", _:
                return cliente.patch(url, {"publicado": True}, format="json")
        return getattr(cliente, metodo)(url)

    def test_sin_sesion_401_y_mesero_cajero_y_cocina_403_sin_cambiar_nada(self):
        vigente = self.con_vigente(publicado=False, usdz=True)
        antes = Modelo3D.objects.filter(pk=vigente.pk).values().get()
        archivos = self.en_disco(self.medios)
        for metodo, accion in self.ACCIONES:
            with self.subTest(metodo=metodo, accion=accion, usuario="sin sesión"):
                self.assertEqual(self.peticion(None, metodo, accion).status_code, 401)
            for rol, usuario in self.roles.items():
                with self.subTest(metodo=metodo, accion=accion, usuario=rol):
                    self.assertEqual(self.peticion(usuario, metodo, accion).status_code, 403)
        self.assertEqual(Modelo3D.objects.filter(pk=vigente.pk).values().get(), antes)
        self.assertEqual(self.en_disco(self.medios), archivos)
        self.assertEqual(self.en_disco(self.pendientes), set())

    def test_el_administrador_si_puede(self):
        esperado = {
            ("get", ""): 200, ("post", ""): 202, ("patch", ""): 200, ("delete", ""): 204,
            ("post", "medida/"): 202, ("post", "usdz/"): 200, ("delete", "usdz/"): 204,
        }
        for (metodo, accion), codigo in esperado.items():
            with self.subTest(metodo=metodo, accion=accion):
                Modelo3D.objects.all().delete()
                self.con_vigente(publicado=False, usdz=True)
                respuesta = self.peticion(self.admin, metodo, accion)
                self.assertEqual(respuesta.status_code, codigo, respuesta.content)

    def test_el_estado_3d_de_la_lista_solo_lo_ve_el_administrador(self):
        self.con_vigente(publicado=False)
        self.assertIn("modelo_3d_estado", self.platos(self.admin, todas=1)[self.plato.pk])
        for usuario in (None, *self.roles.values()):
            with self.subTest(usuario=getattr(usuario, "username", "sin sesión")):
                plato = self.platos(usuario, todas=1)[self.plato.pk]
                self.assertNotIn("modelo_3d_estado", plato)
                self.assertNotIn("modelo_3d_publicado", plato)


class Spec026SubidaApi(BaseApi):
    """S2, S5, S6, S9, S12, S13, S18, S20 y S23 desde la API del panel, con el procesador falso."""

    # --- Subir y consultar -------------------------------------------------------

    def test_subir_responde_202_con_la_fila_en_cola_y_el_procesador_la_deja_lista(self):
        datos = self.subir_por_api().json()
        self.assertEqual(
            (datos["estado"], datos["tarea"], datos["nombre_original"], datos["archivo"], datos["publicado"]),
            ("pendiente", "optimizar", "pollo kiri.glb", None, False),
        )
        self.assertEqual(datos["cambiado_por"], "spec026_admin")
        modelo = Modelo3D.objects.get(pk=self.plato.pk)
        self.assertEqual(modelo.cambiado_por, self.admin)
        # S6: el subido espera fuera de /media, con un nombre generado.
        self.assertEqual(self.en_disco(self.pendientes), {modelo.pendiente.name})
        self.assertRegex(modelo.pendiente.name, r"^[0-9a-f]{32}\.glb$")
        self.assertEqual(self.en_disco(self.medios), set())

        self.assertTrue(self.procesar_siguiente())
        datos = self.estado()
        self.assertEqual((datos["estado"], datos["tarea"], datos["error"]), ("listo", "", ""))
        self.assertRegex(datos["archivo"], URL_MODELO)
        self.assertEqual(datos["medidas_cm"], {"ancho": 26.4, "fondo": 25.9, "alto": 7.2})
        self.assertEqual((datos["triangulos"], datos["medida_corregida"], datos["usdz"]), (1, None, None))
        self.assertEqual(datos["peso"], Modelo3D.objects.get(pk=self.plato.pk).archivo.size)
        self.assertEqual(datos["avisos"], ["Procesado por el procesador falso (optimizar)."])
        self.assertEqual(self.en_disco(self.pendientes), set())

    def test_un_archivo_grande_pasa_por_un_temporal_y_no_deja_nada_atras(self):
        # Más de FILE_UPLOAD_MAX_MEMORY_SIZE (2,5 MB): Django lo escribe en FILE_UPLOAD_TEMP_DIR.
        # Un bloque de tipo desconocido después de JSON y BIN se acepta (S2).
        gltf, binario = fabricar.triangulo()
        gltf["asset"]["extras"] = {"procesador_falso_modo": "ok"}
        datos = fabricar.glb(gltf, binario, extra=[(0x54584554, bytes(3 * MB))])
        self.assertEqual(self.subir_por_api(archivo=self.glb_subido(datos=datos)).status_code, 202)
        modelo = Modelo3D.objects.get(pk=self.plato.pk)
        self.assertEqual(Path(modelo.pendiente.path).read_bytes(), datos)
        self.sin_temporales()

    def test_sin_modelo_responde_200_con_los_limites(self):
        datos = self.estado()
        self.assertEqual((datos["estado"], datos["archivo"], datos["medidas_cm"], datos["avisos"]),
                         ("sin_modelo", None, None, []))
        self.assertEqual(datos["limites"], {
            "peso_maximo_mb": 100, "usdz_peso_maximo_mb": 30, "tiempo_maximo_s": 300,
            "medida_minima_cm": 1.0, "medida_maxima_cm": 200.0,
        })
        self.assertFalse(Modelo3D.objects.exists(), "consultar no crea nada")

    def test_procesador_activo_sigue_al_latido_en_30_segundos(self):
        """S23: con el procesador detenido, `procesador_activo` es falso en 30 s o menos."""
        self.assertFalse(self.estado()["procesador_activo"], "sin latido")
        tocar_latido()
        self.assertTrue(self.estado()["procesador_activo"])
        hace = time.time() - 30
        os.utime(self.latido, (hace, hace))
        self.assertFalse(self.estado()["procesador_activo"])

    def test_un_plato_que_no_existe_da_404(self):
        otro = self.nuevo_plato("Se va")
        Plato.objects.filter(pk=otro.pk).delete()  # `otro` conserva su pk
        peticiones = [
            self.api(self.admin).get(self.url(otro)),
            self.subir_por_api(otro),
            self.publicar(True, otro),
            self.api(self.admin).delete(self.url(otro)),
            self.medida(plato=otro),
            self.subir_usdz(otro),
            self.api(self.admin).delete(self.url(otro, "usdz/")),
        ]
        for respuesta in peticiones:
            with self.subTest(url=respuesta.request["PATH_INFO"], metodo=respuesta.request["REQUEST_METHOD"]):
                self.assertEqual(self.detalle(respuesta, 404), "Ese plato no existe.")
        self.assertEqual(self.en_disco(self.pendientes), set())

    # --- S2–S4 y S5: lo que no sirve no se guarda --------------------------------

    def test_lo_que_no_es_un_glb_valido_se_rechaza_en_palabras_sin_guardar_nada(self):
        externa, binario = fabricar.triangulo()
        externa["buffers"][0]["uri"] = "pollo.bin"
        ktx2, binario_ktx2 = fabricar.triangulo()
        ktx2["extensionsRequired"] = ktx2["extensionsUsed"] = ["KHR_texture_basisu"]
        casos = [
            (b"esto no es un modelo", "no empieza con la firma «glTF»"),
            (fabricar.glb()[:-8], "incompleto"),
            (fabricar.glb(externa, binario), "archivos externos"),
            (fabricar.glb(ktx2, binario_ktx2), "KTX2"),
        ]
        for datos, fragmento in casos:
            with self.subTest(fragmento=fragmento):
                self.assertIn(fragmento, self.detalle(self.subir_por_api(archivo=self.glb_subido(datos=datos)), 400))
        self.assertFalse(Modelo3D.objects.exists())
        self.assertEqual(self.en_disco(self.pendientes) | self.en_disco(self.medios), set())
        self.sin_temporales()

    def test_un_reemplazo_que_no_sirve_no_toca_el_modelo_vigente(self):
        vigente = self.con_vigente(publicado=True)
        antes = Modelo3D.objects.filter(pk=vigente.pk).values().get()
        self.detalle(self.subir_por_api(archivo=self.glb_subido(datos=b"glTF roto")), 400)
        self.assertEqual(Modelo3D.objects.filter(pk=vigente.pk).values().get(), antes)

    def test_sin_archivo_400(self):
        cliente = self.api(self.admin)
        respuestas = [
            cliente.post(self.url(), {"otro": "campo"}, format="multipart"),
            cliente.post(self.url(), {"archivo": "pollo.glb"}, format="json"),
            cliente.post(self.url(), ["archivo"], format="json"),
            cliente.post(self.url(), "{no es JSON", content_type="application/json"),
        ]
        for respuesta in respuestas:
            with self.subTest(cuerpo=respuesta.request.get("CONTENT_TYPE")):
                self.assertEqual(respuesta.status_code, 400, respuesta.content)
                self.assertIn("detalle", respuesta.json())
        self.assertFalse(Modelo3D.objects.exists())

    def test_413_por_el_content_length_sin_leer_el_cuerpo(self):
        """S5: el máximo más el margen del multipart (64 KB), y ni un byte más."""
        with self.settings(MODELO_3D_PESO_MAXIMO_MB=1, MODELO_3D_USDZ_PESO_MAXIMO_MB=1), \
                mock.patch.object(MultiPartParser, "parse", side_effect=AssertionError("se leyó el cuerpo")) as leer:
            glb = self.subir_por_api(CONTENT_LENGTH=str(MB + 64 * 1024 + 1))
            self.con_vigente()
            usdz = self.subir_usdz(CONTENT_LENGTH=str(5 * MB))
        self.assertEqual(self.detalle(glb, 413), "El archivo pesa 1,1 MB; el máximo es 1 MB.")
        self.assertEqual(self.detalle(usdz, 413), "El archivo pesa 5,0 MB; el máximo es 1 MB.")
        leer.assert_not_called()
        self.assertEqual(Modelo3D.objects.get(pk=self.plato.pk).usdz.name, "")
        self.assertEqual(self.en_disco(self.pendientes), set())

    def test_413_por_el_peso_ya_leido(self):
        """S5: el margen del multipart deja pasar un archivo algo mayor; ya leído, se mide."""
        with self.settings(MODELO_3D_PESO_MAXIMO_MB=1, MODELO_3D_USDZ_PESO_MAXIMO_MB=1):
            glb = self.subir_por_api(archivo=self.glb_subido(datos=bytes(MB + 1024)))
            self.con_vigente()
            usdz = self.subir_usdz(archivo=self.usdz_subido(bytes(MB + 1)))
        self.assertEqual(self.detalle(glb, 413), "El archivo pesa 1,1 MB; el máximo es 1 MB.")
        self.assertEqual(self.detalle(usdz, 413), "El archivo pesa 1,1 MB; el máximo es 1 MB.")
        self.assertEqual(Modelo3D.objects.get(pk=self.plato.pk).estado, "listo")
        self.assertEqual(self.en_disco(self.pendientes), set())
        self.sin_temporales()

    def test_sin_content_length_no_llega_ningun_archivo_400(self):
        """S5: Django lee un cuerpo vacío. Lo mismo con un Content-Length que no es número."""
        for largo in ("", "mucho"):
            with self.subTest(largo=largo):
                self.assertIn("No llegó ningún archivo .glb", self.detalle(self.subir_por_api(CONTENT_LENGTH=largo), 400))
        self.assertFalse(Modelo3D.objects.exists())

    # --- S20: las promociones no llevan modelo ---------------------------------

    def test_una_promocion_no_acepta_modelo(self):
        promo = self.nueva_promo()
        self.con_vigente()
        respuestas = [
            self.subir_por_api(promo), self.medida(plato=promo),
            self.subir_usdz(promo), self.publicar(True, promo),
        ]
        for respuesta in respuestas:
            with self.subTest(url=respuesta.request["PATH_INFO"], metodo=respuesta.request["REQUEST_METHOD"]):
                self.assertIn("Las promociones no llevan modelo 3D", self.detalle(respuesta, 400))
        self.assertFalse(Modelo3D.objects.filter(pk=promo.pk).exists())
        self.assertEqual(self.estado(promo)["estado"], "sin_modelo")
        self.assertEqual(self.publicar(False, promo).status_code, 200, "apagar se permite siempre")
        self.assertEqual(self.api(self.admin).delete(self.url(promo)).status_code, 204)
        self.assertEqual(self.en_disco(self.pendientes), set())

    # --- S12 y S13: el vigente sigue mientras se procesa o si falla --------------

    def test_reemplazar_un_publicado_no_cambia_la_api_publica_mientras_se_procesa(self):
        self.con_vigente(publicado=True)
        anterior = self.publico()["modelo_3d"]
        self.assertRegex(anterior, URL_MODELO)

        datos = self.subir_por_api().json()
        self.assertEqual((datos["estado"], datos["archivo"], datos["publicado"]), ("pendiente", anterior, True))
        self.assertEqual(self.publico()["modelo_3d"], anterior)
        reclamar_siguiente()
        self.assertEqual(self.estado()["estado"], "procesando")
        self.assertEqual(self.publico()["modelo_3d"], anterior)

        self.assertTrue(procesar(Modelo3D.objects.get(pk=self.plato.pk)))
        datos = self.estado()
        self.assertEqual((datos["estado"], datos["publicado"]), ("listo", False), "nuevo = sin publicar")
        self.assertNotEqual(datos["archivo"], anterior)
        self.assertIsNone(self.publico()["modelo_3d"])

    def test_si_el_reemplazo_falla_el_anterior_sigue_vigente_publicado_y_a_la_vista(self):
        self.con_vigente(publicado=True)
        anterior = self.publico()["modelo_3d"]
        self.subir_por_api(archivo=self.glb_subido("error"))
        self.assertFalse(self.procesar_siguiente())
        datos = self.estado()
        self.assertEqual(datos["estado"], "error")
        self.assertIn("El modelo usa texturas KTX2", datos["error"])
        self.assertEqual((datos["archivo"], datos["publicado"]), (anterior, True))
        self.assertEqual(self.publico()["modelo_3d"], anterior)
        self.assertEqual(self.en_disco(self.pendientes), set(), "un error no deja su archivo en espera (S24)")

    def test_si_el_procesador_se_pasa_del_tiempo_queda_en_error_y_el_publicado_sigue(self):
        self.con_vigente(publicado=True)
        anterior = self.publico()["modelo_3d"]
        self.subir_por_api(archivo=self.glb_subido("lento"))
        with self.settings(MODELO_3D_TIEMPO_MAXIMO_S=1):
            self.assertFalse(self.procesar_siguiente())
        datos = self.estado()
        self.assertEqual(datos["estado"], "error")
        self.assertIn("tardó más de 1 segundo", datos["error"])
        self.assertEqual(self.publico()["modelo_3d"], anterior)

    # --- S18: quitar el modelo o el plato borra los archivos ---------------------

    def test_quitar_el_modelo_lo_borra_con_sus_archivos(self):
        vigente = self.con_vigente(usdz=True)
        retirado = default_storage.save(ruta_glb(None, "x.glb"), ContentFile(b"glTF"))
        Modelo3D.objects.filter(pk=vigente.pk).update(retirados=[{"ruta": retirado, "hasta": "2999-01-01T00:00:00+00:00"}])
        self.subir_por_api()
        self.assertEqual(len(self.en_disco(self.medios)), 3)
        self.assertEqual(len(self.en_disco(self.pendientes)), 1)

        respuesta = self.api(self.admin).delete(self.url())
        self.assertEqual(respuesta.status_code, 204)
        self.assertFalse(Modelo3D.objects.exists())
        self.assertEqual(self.en_disco(self.medios) | self.en_disco(self.pendientes), set())
        self.assertEqual(self.estado()["estado"], "sin_modelo")
        self.assertEqual(self.api(self.admin).delete(self.url()).status_code, 204, "quitar dos veces no falla")

    def test_borrar_el_plato_por_la_api_borra_sus_archivos(self):
        self.con_vigente(usdz=True)
        self.subir_por_api()
        respuesta = self.api(self.admin).delete(f"/api/platos/{self.plato.pk}/")
        self.assertEqual(respuesta.status_code, 204)
        self.assertEqual(self.en_disco(self.medios) | self.en_disco(self.pendientes), set())

    def test_el_formulario_del_plato_no_toca_el_modelo(self):
        vigente = self.con_vigente(publicado=False)
        respuesta = self.api(self.admin).patch(f"/api/platos/{self.plato.pk}/", {
            "nombre": "Pollo kiri 3D", "modelo_3d": None, "modelo_3d_publicado": True, "publicado": True,
        }, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertNotIn("modelo_3d", respuesta.json())
        vigente.refresh_from_db()
        self.assertEqual((vigente.publicado, vigente.archivo.name != ""), (False, True))

    # --- Publicar en AR (P5) -------------------------------------------------------

    def test_publicar_exige_archivo_vigente_y_apagar_se_permite_siempre(self):
        self.assertIn("no tiene un modelo listo", self.detalle(self.publicar(True), 409))
        self.assertEqual(self.publicar(False).json()["estado"], "sin_modelo")
        self.subir_por_api()
        self.assertIn("no tiene un modelo listo", self.detalle(self.publicar(True), 409))
        self.assertTrue(self.procesar_siguiente())

        datos = self.publicar(True).json()
        self.assertEqual((datos["publicado"], datos["cambiado_por"]), (True, "spec026_admin"))
        self.assertTrue(Modelo3D.objects.get(pk=self.plato.pk).publicado)
        self.assertFalse(self.publicar(False).json()["publicado"])
        for valor in ("true", 1, None):
            with self.subTest(valor=valor):
                self.assertIn("verdadero o falso", self.detalle(self.publicar(valor), 400))

    def test_con_el_ultimo_trabajo_en_error_se_puede_publicar_el_vigente(self):
        vigente = self.con_vigente(publicado=False)
        Modelo3D.objects.filter(pk=vigente.pk).update(estado="error", error="El reemplazo falló.")
        self.assertTrue(self.publicar(True).json()["publicado"])

    # --- Medida (S9 desde la API) --------------------------------------------------

    def test_corregir_la_medida_reescala_sin_despublicar(self):
        self.con_vigente(publicado=True, medidas={"ancho": 20, "fondo": 30, "alto": 10})
        anterior = self.publico()["modelo_3d"]
        respuesta = self.medida("ancho", 26)
        self.assertEqual(respuesta.status_code, 202, respuesta.content)
        datos = respuesta.json()
        self.assertEqual((datos["estado"], datos["tarea"], datos["publicado"]), ("pendiente", "escalar", True))
        self.assertEqual(datos["medida_corregida"], {"eje": "ancho", "cm": 26.0})
        self.assertEqual(self.publico()["modelo_3d"], anterior, "mientras se reescala, se ve el anterior")

        self.assertTrue(self.procesar_siguiente())
        datos = self.estado()
        self.assertEqual(datos["medidas_cm"], {"ancho": 26.0, "fondo": 39.0, "alto": 13.0})
        self.assertTrue(datos["publicado"], "reescalar no despublica (pregunta 19)")
        nuevo = self.publico()["modelo_3d"]
        self.assertRegex(nuevo, URL_MODELO)
        self.assertNotEqual(nuevo, anterior)

    def test_la_medida_acepta_coma_decimal_y_redondea_a_un_decimal(self):
        self.con_vigente()
        self.assertEqual(self.medida("fondo", "25,96").json()["medida_corregida"], {"eje": "fondo", "cm": 26.0})

    def test_medida_con_un_trabajo_en_curso_o_sin_archivo_vigente_409(self):
        self.assertIn("no tiene un modelo listo", self.detalle(self.medida(), 409))
        self.subir_por_api()
        self.assertIn("no tiene un modelo listo", self.detalle(self.medida(), 409))

        Modelo3D.objects.all().delete()
        self.con_vigente()
        self.subir_por_api()
        self.assertEqual(self.detalle(self.medida(), 409), "Espera a que termine el proceso del modelo.")
        reclamar_siguiente()
        self.assertEqual(self.detalle(self.medida(), 409), "Espera a que termine el proceso del modelo.")

    def test_medida_invalida_400(self):
        vigente = self.con_vigente()
        for eje in ("diametro", None, ""):
            with self.subTest(eje=eje):
                self.assertIn("ancho, fondo o alto", self.detalle(self.medida(eje, 26), 400))
        for cm in (0.5, 0.94, 200.1, 1000, -26, "abc", "", True, None, "NaN", "Infinity", "1e999999", [26]):
            with self.subTest(cm=cm):
                self.assertIn("de 1 a 200 cm", self.detalle(self.medida("ancho", cm), 400))
        Modelo3D.objects.filter(pk=vigente.pk).update(alto_cm=Decimal("0"))
        self.assertIn("no tiene alto", self.detalle(self.medida("alto", 10), 400))
        vigente.refresh_from_db()
        self.assertEqual((vigente.estado, vigente.medida_eje), ("listo", ""))
        for cm in (1, 200, 0.96):
            with self.subTest(cm=cm):
                Modelo3D.objects.filter(pk=vigente.pk).update(estado="listo", tarea="")
                self.assertEqual(self.medida("ancho", cm).status_code, 202)

    # --- USDZ propio (spec §8) -----------------------------------------------------

    def test_usdz_sin_archivo_vigente_o_con_un_trabajo_en_curso_409(self):
        self.assertIn("no tiene un modelo listo", self.detalle(self.subir_usdz(), 409))
        self.subir_por_api()
        self.assertIn("no tiene un modelo listo", self.detalle(self.subir_usdz(), 409))
        Modelo3D.objects.all().delete()
        self.con_vigente()
        self.subir_por_api()
        self.assertEqual(self.detalle(self.subir_usdz(), 409), "Espera a que termine el proceso del modelo.")
        self.assertEqual(Modelo3D.objects.get(pk=self.plato.pk).usdz.name, "")

    def test_usdz_sin_confirmar_400(self):
        self.con_vigente()
        for confirmado in (None, "false", "", "sí"):
            with self.subTest(confirmado=confirmado):
                self.assertIn("Confirma que revisaste el USDZ", self.detalle(self.subir_usdz(confirmado=confirmado), 400))
        self.assertEqual(Modelo3D.objects.get(pk=self.plato.pk).usdz.name, "")

    def test_un_usdz_mal_formado_se_rechaza_sin_guardar_nada(self):
        """S11 desde la API."""
        self.con_vigente()
        archivos = self.en_disco(self.medios)
        casos = [
            (fabricar.usdz(comprimir=True), "comprimido"),
            (fabricar.usdz((("../modelo.usdc", fabricar.USDC_FALSO),)), "ruta no permitida"),
            (b"no es un zip", "no es un USDZ"),
        ]
        for datos, fragmento in casos:
            with self.subTest(fragmento=fragmento):
                self.assertIn(fragmento, self.detalle(self.subir_usdz(archivo=self.usdz_subido(datos)), 400))
        self.assertEqual(self.en_disco(self.medios), archivos)
        self.assertEqual(self.subir_usdz(archivo=self.usdz_subido(b"")).status_code, 400)

    def test_el_usdz_propio_se_guarda_reemplaza_y_quita_con_gracia(self):
        self.con_vigente(publicado=True)
        datos = self.subir_usdz().json()
        self.assertRegex(datos["usdz"], URL_USDZ)
        self.assertEqual(self.publico()["modelo_3d_usdz"], datos["usdz"])
        primero = Modelo3D.objects.get(pk=self.plato.pk).usdz.name

        segundo = self.subir_usdz().json()["usdz"]
        self.assertNotEqual(segundo, datos["usdz"])
        modelo = Modelo3D.objects.get(pk=self.plato.pk)
        self.assertEqual([r["ruta"] for r in modelo.retirados], [primero], "el anterior vive la gracia (regla 16)")
        self.assertTrue((self.medios / primero).is_file())

        self.assertEqual(self.api(self.admin).delete(self.url(accion="usdz/")).status_code, 204)
        modelo.refresh_from_db()
        self.assertEqual(modelo.usdz.name, "")
        self.assertEqual(len(modelo.retirados), 2)
        self.assertIsNone(self.estado()["usdz"])
        self.assertIsNone(self.publico()["modelo_3d_usdz"])
        self.assertIsNotNone(self.publico()["modelo_3d"], "el GLB sigue")
        self.assertEqual(self.api(self.admin).delete(self.url(accion="usdz/")).status_code, 204)

    def test_con_un_trabajo_en_curso_el_usdz_se_puede_quitar(self):
        self.con_vigente(usdz=True)
        self.subir_por_api()
        self.assertEqual(self.api(self.admin).delete(self.url(accion="usdz/")).status_code, 204)
        self.assertEqual(Modelo3D.objects.get(pk=self.plato.pk).usdz.name, "")


class Spec026MenuPublico(BaseApi):
    """S16, S13, S17 y S22: lo que entrega `GET /api/platos/` al cliente, y el estado 3D del panel."""

    def test_con_el_interruptor_en_no_el_modelo_es_null(self):
        self.con_vigente(publicado=True, usdz=True)
        self.interruptor(False)
        plato = self.publico()
        self.assertEqual((plato["modelo_3d"], plato["modelo_3d_usdz"]), (None, None))

    def test_en_si_y_sin_publicar_es_null(self):
        self.con_vigente(publicado=False, usdz=True)
        plato = self.publico()
        self.assertEqual((plato["modelo_3d"], plato["modelo_3d_usdz"]), (None, None))

    def test_en_si_publicado_y_con_archivo_vigente_es_la_url(self):
        vigente = self.con_vigente(publicado=True)
        plato = self.publico()
        self.assertEqual(plato["modelo_3d"], f"http://testserver/media/{vigente.archivo.name}")
        self.assertIsNone(plato["modelo_3d_usdz"], "sin USDZ propio")
        self.assertIsNone(self.publico(self.nuevo_plato("Sin modelo"))["modelo_3d"])

        Modelo3D.objects.all().delete()
        vigente = self.con_vigente(publicado=True, usdz=True)
        self.assertEqual(self.publico()["modelo_3d_usdz"], f"http://testserver/media/{vigente.usdz.name}")

    def test_tambien_con_el_ultimo_trabajo_en_proceso_o_con_error(self):
        vigente = self.con_vigente(publicado=True)
        url = self.publico()["modelo_3d"]
        for estado, tarea, error in (("pendiente", "escalar", ""), ("procesando", "escalar", ""),
                                     ("error", "", "El reescalado falló.")):
            with self.subTest(estado=estado):
                Modelo3D.objects.filter(pk=vigente.pk).update(estado=estado, tarea=tarea, error=error)
                self.assertEqual(self.publico()["modelo_3d"], url)

    def test_un_primer_archivo_en_proceso_o_con_error_no_se_ve(self):
        modelo = self.subir()
        self.assertIsNone(self.publico()["modelo_3d"])
        modelos_3d.registrar_error(modelo, "No sirvió.")
        self.assertIsNone(self.publico()["modelo_3d"])

    def test_nunca_en_una_promocion(self):
        promo = self.nueva_promo()
        # Por fuera de la API (que lo impide, S20): un modelo publicado de una promoción.
        self.con_vigente(promo, publicado=True)
        self.assertIsNone(self.publico(promo)["modelo_3d"])
        self.assertIsNone(self.platos(self.admin, todas=1)[promo.pk]["modelo_3d"])

    def test_apagar_y_encender_el_interruptor_no_cambia_publicado(self):
        """S22, con el interruptor tocado desde el panel (`/api/configuracion/`)."""
        publicado = self.con_vigente(publicado=True)
        sin_publicar = self.con_vigente(self.nuevo_plato("Ajiaco"), publicado=False)
        url = self.publico()["modelo_3d"]
        interruptor = Parametro.objects.get(clave=CLAVE_INTERRUPTOR)
        for valor in ("no", "si"):
            respuesta = self.api(self.admin).patch(f"/api/configuracion/{interruptor.pk}/", {"valor": valor}, format="json")
            self.assertEqual(respuesta.status_code, 200, respuesta.content)
            self.assertEqual(
                dict(Modelo3D.objects.values_list("pk", "publicado")),
                {publicado.pk: True, sin_publicar.pk: False},
            )
            self.assertEqual(self.publico()["modelo_3d"], url if valor == "si" else None)
        self.assertIsNone(self.publico(sin_publicar.plato)["modelo_3d"])

    def test_el_panel_ve_el_estado_3d_de_cada_plato_con_todas(self):
        self.con_vigente(publicado=True)
        sin_publicar = self.con_vigente(self.nuevo_plato("Ajiaco"), publicado=False)
        en_cola = self.subir(self.nuevo_plato("Bandeja"))
        con_error = self.subir(self.nuevo_plato("Sancocho"))
        modelos_3d.registrar_error(con_error, "No sirvió.")
        sin_modelo = self.nuevo_plato("Arepa")
        esperado = {
            self.plato.pk: ("listo", True), sin_publicar.pk: ("listo", False), en_cola.pk: ("pendiente", False),
            con_error.pk: ("error", False), sin_modelo.pk: ("sin_modelo", False),
        }
        panel = self.platos(self.admin, todas=1)
        estados = {pk: (panel[pk]["modelo_3d_estado"], panel[pk]["modelo_3d_publicado"]) for pk in esperado}
        self.assertEqual(estados, esperado)
        for plato in self.platos().values():
            self.assertNotIn("modelo_3d_estado", plato)

    @override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
    def test_detras_del_proxy_https_el_modelo_sale_con_https(self):
        """S17: la AR del celular no abre un modelo por http://."""
        self.con_vigente(publicado=True, usdz=True)
        platos = self.api().get("/api/platos/", HTTP_X_FORWARDED_PROTO="https").json()["results"]
        plato = next(p for p in platos if p["id"] == self.plato.pk)
        self.assertTrue(plato["modelo_3d"].startswith("https://"))
        self.assertTrue(plato["modelo_3d_usdz"].startswith("https://"))
        datos = self.api(self.admin).get(self.url(), HTTP_X_FORWARDED_PROTO="https").json()
        self.assertTrue(datos["archivo"].startswith("https://"))

    def test_sin_consultas_de_mas_con_20_platos_con_modelo(self):
        """Ni el público ni el panel hacen una consulta por plato (`select_related`)."""
        def con_modelos(cantidad, desde):
            platos = Plato.objects.bulk_create([
                Plato(categoria=self.categoria, nombre=f"Plato 3D {desde + i}", precio=10000)
                for i in range(cantidad)
            ])
            Modelo3D.objects.bulk_create([
                Modelo3D(plato=p, estado="listo", tarea="", publicado=True,
                         archivo=ruta_glb(None, ""), usdz=ruta_usdz(None, ""))
                for p in platos
            ])

        con_modelos(2, 0)
        for params, usuario in (({}, None), ({"todas": 1}, self.admin)):
            with self.subTest(**params):
                self.platos(usuario, **params)  # la configuración queda en caché
                with CaptureQueriesContext(connection) as pocos:
                    self.platos(usuario, **params)
                con_modelos(18, len(Plato.objects.all()))
                with self.assertNumQueries(len(pocos)):
                    platos = self.platos(usuario, **params)
                con_url = [p for p in platos.values() if p["modelo_3d"]]
                self.assertGreaterEqual(len(con_url), 20)
