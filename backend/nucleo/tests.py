import importlib

from django.apps import apps as registro
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from configuracion.models import Parametro
from nucleo.catalogo import CATALOGO, CODIGOS, PERMISOS_MESERO_SIN_COBRO
from nucleo.models import Rol
from nucleo.permisos import tiene_permiso
from nucleo.pruebas import con_rol
from nucleo.roles import asegurar_rol_de_fabrica

migracion_roles = importlib.import_module("nucleo.migrations.0002_roles_de_fabrica")
migracion_impresoras = importlib.import_module("nucleo.migrations.0003_permiso_impresoras")


def api(usuario=None):
    cliente = APIClient()
    if usuario is not None:
        cliente.force_authenticate(usuario)
    return cliente


def quitar_cobro_al_mesero():
    """Lo que deja la migración si «meseros-pueden-cobrar» estaba en no."""
    rol = asegurar_rol_de_fabrica("mesero").rol
    rol.permisos = list(PERMISOS_MESERO_SIN_COBRO)
    rol.save()


class PerfilPersonalTests(TransactionTestCase):
    """SPEC-021 y SPEC-027: el perfil expone los roles, los permisos y el cobro."""

    def setUp(self):
        cache.clear()
        self.mesero = User.objects.create_user("perfil_mesero", password="x")
        self.cajero = User.objects.create_user("perfil_cajero", password="x")

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def test_expone_todos_los_roles_y_prioriza_cajero(self):
        con_rol(self.mesero, "mesero")
        con_rol(self.mesero, "cajero")
        perfil = api(self.mesero).get("/api/auth/perfil/").json()
        self.assertEqual(perfil["roles"], ["cajero", "mesero"])
        self.assertEqual(perfil["rol"], "cajero")
        self.assertEqual(perfil["rol_nombre"], "Cajero")
        self.assertTrue(perfil["puede_cobrar"])

    def test_forma_del_perfil(self):
        con_rol(self.cajero, "cajero")
        perfil = api(self.cajero).get("/api/auth/perfil/").json()
        self.assertEqual(
            set(perfil), {
                "id", "usuario", "nombre", "rol", "rol_nombre", "roles", "permisos", "puede_cobrar"})
        self.assertEqual(
            perfil["permisos"], [c for c in CODIGOS if c.startswith(("servicio.", "caja."))])

    def test_superusuario_tiene_todos_los_permisos(self):
        jefe = User.objects.create_superuser("perfil_jefe", password="x")
        perfil = api(jefe).get("/api/auth/perfil/").json()
        self.assertEqual((perfil["rol"], perfil["rol_nombre"]), ("admin", "Administrador"))
        self.assertEqual(perfil["permisos"], list(CODIGOS))

    def test_el_mesero_cobra_segun_su_rol(self):
        """Antes lo decidía el parámetro «meseros-pueden-cobrar»; ahora su rol."""
        con_rol(self.mesero, "mesero")
        quitar_cobro_al_mesero()
        self.assertFalse(api(self.mesero).get("/api/auth/perfil/").json()["puede_cobrar"])

        rol = Group.objects.get(name="mesero").rol
        rol.permisos = rol.permisos + ["caja.cobrar"]
        rol.save()
        self.assertTrue(api(self.mesero).get("/api/auth/perfil/").json()["puede_cobrar"])

    def test_cajero_siempre_cobra(self):
        con_rol(self.cajero, "cajero")
        quitar_cobro_al_mesero()
        self.assertTrue(api(self.cajero).get("/api/auth/perfil/").json()["puede_cobrar"])


class ParametroCobroTests(TransactionTestCase):
    """
    SPEC-014 (2026-09-16) decía que «Los meseros también pueden cobrar» se
    elegía en Configuración → Cobro. Desde SPEC-027 es el permiso `caja.cobrar`
    del rol mesero, y se cambia en Roles y permisos, igual sin reiniciar.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = con_rol(User.objects.create_user("cobro_admin", password="x"), "admin")
        self.mesero = con_rol(User.objects.create_user("cobro_mesero", password="x"), "mesero")

    def puede_cobrar(self):
        return api(self.mesero).get("/api/auth/perfil/").json()["puede_cobrar"]

    def test_editar_el_rol_cambia_quien_cobra_sin_reiniciar(self):
        self.assertTrue(self.puede_cobrar())
        rol = Group.objects.get(name="mesero").rol
        sin_caja = [c for c in rol.permisos if not c.startswith("caja.")]
        r = api(self.admin).patch(f"/api/roles/{rol.id}/", {"permisos": sin_caja}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(self.puede_cobrar())
        # Y el servidor lo impide, no solo la interfaz.
        self.assertEqual(api(self.mesero).get("/api/movimientos/").status_code, 403)

        api(self.admin).patch(
            f"/api/roles/{rol.id}/", {"permisos": sin_caja + ["caja.cobrar"]}, format="json")
        self.assertTrue(self.puede_cobrar())

    def test_la_migracion_conserva_el_valor_escrito_a_mano(self):
        # La migración 0007 de configuración sigue existiendo en el historial.
        migracion = importlib.import_module("configuracion.migrations.0007_grupo_cobro")
        Parametro.objects.create(
            clave="meseros-pueden-cobrar", etiqueta="x", grupo=Parametro.GRUPO_COBRO,
            tipo=Parametro.BOOLEANO, valor="si")
        casos = {"no": "no", "No ": "no", "false": "no", "si": "si", "Sí": "si", "": "si"}
        for escrito, esperado in casos.items():
            Parametro.objects.filter(clave="meseros-pueden-cobrar").update(
                valor=escrito, tipo=Parametro.TEXTO, grupo=Parametro.GRUPO_CONTACTO)
            migracion.mover_a_cobro(registro, None)
            p = Parametro.objects.get(clave="meseros-pueden-cobrar")
            self.assertEqual((p.valor, p.tipo, p.grupo), (esperado, "booleano", "cobro"), escrito)


class CatalogoTests(TestCase):
    """El catálogo es exactamente la tabla de SPEC-027, con texto para la pantalla."""

    def test_los_codigos_son_los_de_la_spec(self):
        self.assertEqual(list(CODIGOS), [
            "servicio.pedidos", "servicio.salon", "servicio.salon.cambiar", "servicio.llamados",
            "caja.turnos", "caja.cobrar", "caja.libro", "caja.clientes",
            "cocina.tablero",
            "admin.sitio", "admin.menu", "admin.mesas", "admin.estaciones",
            # SPEC-028
            "admin.impresoras",
            "admin.personal", "admin.cobro", "admin.turnos",
        ])
        prefijo = {"Servicio": "servicio.", "Caja": "caja.", "Cocina": "cocina.",
                   "Administración": "admin."}
        for codigo, grupo, nombre, explicacion in CATALOGO:
            self.assertTrue(codigo.startswith(prefijo[grupo]), codigo)
            self.assertTrue(nombre and explicacion, codigo)

    def test_la_api_del_catalogo_exige_admin_personal(self):
        admin = con_rol(User.objects.create_user("cat_admin", password="x"), "admin")
        r = api(admin).get("/api/roles/catalogo/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([p["codigo"] for p in r.json()], list(CODIGOS))
        self.assertEqual(set(r.json()[0]), {"codigo", "grupo", "nombre", "explicacion"})

        cajero = con_rol(User.objects.create_user("cat_cajero", password="x"), "cajero")
        self.assertEqual(api(cajero).get("/api/roles/catalogo/").status_code, 403)
        self.assertIn(api().get("/api/roles/catalogo/").status_code, (401, 403))


class MigracionRolesTests(TestCase):
    """La migración de datos deja a cada rol de fábrica con lo mismo de antes."""

    def correr(self, valor_parametro):
        Rol.objects.all().delete()
        Group.objects.all().delete()
        Parametro.objects.filter(clave="meseros-pueden-cobrar").delete()
        if valor_parametro is not None:
            Parametro.objects.create(
                clave="meseros-pueden-cobrar", etiqueta="x", grupo=Parametro.GRUPO_COBRO,
                tipo=Parametro.BOOLEANO, valor=valor_parametro)
        migracion_roles.crear_roles(registro, None)
        # SPEC-028 agregó un permiso después: se corren las dos, como en una
        # base que se migra de cero.
        migracion_impresoras.dar_permiso(registro, None)
        return {r.grupo.name: r.permisos for r in Rol.objects.select_related("grupo")}

    def test_parametro_en_si(self):
        roles = self.correr("si")
        servicio = [c for c in CODIGOS if c.startswith("servicio.")]
        caja = [c for c in CODIGOS if c.startswith("caja.")]
        self.assertEqual(sorted(roles["admin"]), sorted(CODIGOS))
        self.assertEqual(sorted(roles["cajero"]), sorted(servicio + caja))
        self.assertEqual(sorted(roles["mesero"]), sorted(servicio + caja))
        self.assertEqual(roles["cocina"], ["cocina.tablero"])
        self.assertTrue(all(r.es_sistema for r in Rol.objects.all()))
        # El parámetro se retira: ya no hay dos fuentes de verdad.
        self.assertFalse(Parametro.objects.filter(clave="meseros-pueden-cobrar").exists())

    def test_parametro_en_no_deja_al_mesero_solo_con_servicio(self):
        roles = self.correr("no")
        self.assertEqual(sorted(roles["mesero"]), sorted(PERMISOS_MESERO_SIN_COBRO))

    def test_sin_parametro_el_mesero_cobra_como_antes(self):
        self.assertIn("caja.cobrar", self.correr(None)["mesero"])

    def test_is_staff_pasa_al_grupo_admin(self):
        staff = User.objects.create_user("mig_staff", password="x", is_staff=True)
        self.correr("si")
        self.assertEqual(list(staff.groups.values_list("name", flat=True)), ["admin"])

    def test_deshacer_devuelve_el_parametro(self):
        self.correr("no")
        migracion_roles.deshacer(registro, None)
        self.assertEqual(Parametro.objects.get(clave="meseros-pueden-cobrar").valor, "no")
        self.assertFalse(Rol.objects.exists())


# --- Equivalencia: cada rol de fábrica conserva exactamente su acceso --------
# Matriz escrita a mano con las reglas de ANTES de SPEC-027:
#   EsMesero = mesero | cajero | administrador
#   PuedeCobrar = administrador | cajero | mesero (si el parámetro lo permitía)
#   IsAdminUser = administrador · EsCocina = cocina | administrador
#   CocinaOAdmin = cocina | administrador
# «mesero_sin_cobro» es el mesero con el parámetro en no.

ROLES_PRUEBA = ("admin", "cajero", "mesero", "mesero_sin_cobro", "cocina")
SERVICIO = {"admin", "cajero", "mesero", "mesero_sin_cobro"}
CAJA = {"admin", "cajero", "mesero"}
ADMIN = {"admin"}
COCINA = {"admin", "cocina"}
TODOS = set(ROLES_PRUEBA)

MATRIZ = [
    # (método, url, quiénes pasan)
    ("get", "/api/mesas/", SERVICIO),
    ("get", "/api/mesas/salon/", SERVICIO),
    ("get", "/api/pedidos/", SERVICIO),
    ("get", "/api/pedidos/notificaciones/", SERVICIO),
    ("get", "/api/cuentas/", SERVICIO),
    ("get", "/api/cajas/", SERVICIO),
    ("get", "/api/turnos/actual/", CAJA),
    ("get", "/api/movimientos/", CAJA),
    ("get", "/api/categorias-gasto/", CAJA),
    ("get", "/api/ventas/", CAJA),
    ("get", "/api/reportes/", CAJA),
    ("get", "/api/activos/", CAJA),
    ("get", "/api/clientes/", CAJA),
    ("get", "/api/comandas/", COCINA),
    ("get", "/api/estaciones/", COCINA),
    ("post", "/api/estaciones/", ADMIN),
    ("get", "/api/impresoras/", ADMIN),
    ("get", "/api/impresion/lugares/", ADMIN),
    ("get", "/api/turnos/", ADMIN),
    ("get", "/api/configuracion/", ADMIN),
    ("get", "/api/usuarios/", ADMIN),
    ("get", "/api/roles/", ADMIN),
    ("get", "/api/mesas-admin/", ADMIN),
    ("post", "/api/categorias/", ADMIN),
    ("post", "/api/cajas/", ADMIN),
    ("post", "/api/categorias-gasto/", ADMIN),
    ("post", "/api/platos/999999/disponibilidad/", COCINA),
    ("post", "/api/platos/999999/modelo-3d/", ADMIN),
    # Lecturas públicas: siguen sin pedir sesión.
    ("get", "/api/categorias/", TODOS),
    ("get", "/api/platos/", TODOS),
    ("get", "/api/configuracion/publica/", TODOS),
]


def pedir(cliente, metodo, url):
    if metodo == "get":
        return cliente.get(url)
    return cliente.post(url, {}, format="json")


class EquivalenciaRolesDeFabricaTests(TestCase):

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        # Un rol «mesero sin cobro» aparte, para probar los dos casos del
        # parámetro en la misma corrida sin tocar el mesero de fábrica.
        sin_cobro = Group.objects.create(name="mesero_sin_cobro")
        Rol.objects.create(grupo=sin_cobro, permisos=list(PERMISOS_MESERO_SIN_COBRO))
        self.usuarios = {
            nombre: con_rol(User.objects.create_user(f"eq_{nombre}", password="x"), nombre)
            for nombre in ROLES_PRUEBA
        }

    def test_cada_rol_conserva_su_acceso(self):
        for metodo, url, permitidos in MATRIZ:
            for nombre, usuario in self.usuarios.items():
                with self.subTest(url=url, metodo=metodo, rol=nombre):
                    r = pedir(api(usuario), metodo, url)
                    if nombre in permitidos:
                        self.assertNotIn(r.status_code, (401, 403), r.content[:200])
                    else:
                        self.assertEqual(r.status_code, 403, r.content[:200])

    def test_el_superusuario_pasa_por_todo(self):
        jefe = User.objects.create_superuser("eq_jefe", password="x")
        for metodo, url, _ in MATRIZ:
            with self.subTest(url=url):
                self.assertNotIn(pedir(api(jefe), metodo, url).status_code, (401, 403))

    def test_is_staff_ya_no_es_la_puerta(self):
        staff = User.objects.create_user("eq_staff", password="x", is_staff=True)
        self.assertEqual(api(staff).get("/api/configuracion/").status_code, 403)
        self.assertFalse(tiene_permiso(staff, "admin.sitio"))

    def test_sin_sesion_solo_lo_publico(self):
        self.assertIn(api().get("/api/mesas/salon/").status_code, (401, 403))
        self.assertEqual(api().get("/api/platos/").status_code, 200)


class RolSoloSalonTests(TestCase):
    """El ejemplo de la spec: alguien que solo ve las mesas."""

    def setUp(self):
        self.admin = con_rol(User.objects.create_user("salon_admin", password="x"), "admin")

    def test_rol_a_la_medida_solo_salon(self):
        r = api(self.admin).post("/api/roles/", {
            "nombre": "Solo salón", "descripcion": "Recibe a los clientes",
            "permisos": ["servicio.salon"],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        rol_id = r.json()["id"]

        r = api(self.admin).post("/api/usuarios/", {
            "username": "Anfitriona", "password": "secreta1", "rol": rol_id,
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["rol_nombre"], "Solo salón")
        anfitriona = User.objects.get(username="anfitriona")

        perfil = api(anfitriona).get("/api/auth/perfil/").json()
        self.assertEqual(perfil["permisos"], ["servicio.salon"])
        self.assertEqual((perfil["rol"], perfil["rol_nombre"]), ("Solo salón", "Solo salón"))
        self.assertFalse(perfil["puede_cobrar"])

        cli = api(anfitriona)
        self.assertEqual(cli.get("/api/mesas/salon/").status_code, 200)
        for url in ("/api/pedidos/", "/api/turnos/actual/", "/api/movimientos/", "/api/ventas/",
                    "/api/clientes/", "/api/comandas/", "/api/configuracion/",
                    "/api/usuarios/", "/api/roles/", "/api/mesas-admin/", "/api/turnos/"):
            self.assertEqual(cli.get(url).status_code, 403, url)
        self.assertEqual(cli.post("/api/mesas/X/estado/", {}, format="json").status_code, 403)


class RolesCrudTests(TestCase):

    def setUp(self):
        self.admin = con_rol(User.objects.create_user("crud_admin", password="x"), "admin")
        self.c = api(self.admin)
        for nombre in ("cajero", "mesero", "cocina"):
            asegurar_rol_de_fabrica(nombre)

    def test_lista_con_cantidad_de_usuarios(self):
        con_rol(User.objects.create_user("crud_m1", password="x"), "mesero")
        con_rol(User.objects.create_user("crud_m2", password="x"), "mesero")
        filas = {r["nombre"]: r for r in self.c.get("/api/roles/").json()}
        self.assertEqual(filas["mesero"]["usuarios"], 2)
        self.assertEqual(filas["admin"]["usuarios"], 1)
        self.assertEqual(filas["mesero"]["etiqueta"], "Mesero")
        self.assertTrue(filas["mesero"]["es_sistema"])
        self.assertEqual(
            set(filas["mesero"]),
            {"id", "nombre", "etiqueta", "descripcion", "permisos", "es_sistema", "usuarios"})

    def test_crear_editar_y_borrar(self):
        r = self.c.post("/api/roles/", {
            "nombre": "Barista",
            "permisos": ["cocina.tablero", "servicio.pedidos", "servicio.pedidos"],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        # Sin repetidos y en el orden del catálogo.
        self.assertEqual(r.json()["permisos"], ["servicio.pedidos", "cocina.tablero"])
        self.assertFalse(r.json()["es_sistema"])
        rid = r.json()["id"]

        r = self.c.patch(f"/api/roles/{rid}/", {"nombre": "Barra", "permisos": ["cocina.tablero"]},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(Group.objects.filter(name="Barra").exists())

        self.assertEqual(self.c.delete(f"/api/roles/{rid}/").status_code, 204)
        self.assertFalse(Group.objects.filter(name="Barra").exists())

    def test_validaciones(self):
        r = self.c.post("/api/roles/", {"nombre": "X", "permisos": ["caja.robar"]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/roles/", {"nombre": "MESERO", "permisos": []}, format="json")
        self.assertEqual(r.status_code, 400)
        mesero = Group.objects.get(name="mesero").rol
        r = self.c.patch(f"/api/roles/{mesero.id}/", {"nombre": "Camarero"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_un_rol_de_fabrica_no_se_borra_pero_si_se_edita(self):
        cocina = Group.objects.get(name="cocina").rol
        self.assertEqual(self.c.delete(f"/api/roles/{cocina.id}/").status_code, 400)
        r = self.c.patch(f"/api/roles/{cocina.id}/",
                         {"permisos": ["cocina.tablero", "servicio.salon"]}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_un_rol_con_usuarios_no_se_borra(self):
        rol = Rol.objects.create(grupo=Group.objects.create(name="Temporal"), permisos=[])
        con_rol(User.objects.create_user("crud_t", password="x", is_active=False), "Temporal")
        self.assertEqual(self.c.delete(f"/api/roles/{rol.id}/").status_code, 400)
        self.assertTrue(Rol.objects.filter(pk=rol.id).exists())

    def test_solo_con_admin_personal(self):
        cajero = con_rol(User.objects.create_user("crud_cajero", password="x"), "cajero")
        self.assertEqual(api(cajero).get("/api/roles/").status_code, 403)
        self.assertEqual(
            api(cajero).post("/api/roles/", {"nombre": "Y"}, format="json").status_code, 403)

    def test_usuarios_acepta_rol_por_nombre_o_id(self):
        r = self.c.post("/api/usuarios/",
                        {"username": "u1", "password": "secreta1", "rol": "cajero"}, format="json")
        self.assertEqual((r.status_code, r.json()["rol_actual"]), (201, "cajero"))
        cocina = Group.objects.get(name="cocina").rol
        r = self.c.patch(f"/api/usuarios/{r.json()['id']}/", {"rol": cocina.id}, format="json")
        self.assertEqual((r.status_code, r.json()["rol_actual"]), (200, "cocina"))
        r = self.c.post("/api/usuarios/",
                        {"username": "u2", "password": "secreta1", "rol": "nadie"}, format="json")
        self.assertEqual(r.status_code, 400)
        # El panel ya puede crear administradores (antes solo mesero/cajero/cocina).
        r = self.c.post("/api/usuarios/",
                        {"username": "u3", "password": "secreta1", "rol": "admin"}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_el_nombre_de_la_persona_se_guarda_y_se_corrige(self):
        r = self.c.post("/api/usuarios/", {
            "username": "ana.p", "password": "clave123", "rol": "mesero",
            "nombre": "Ana Pérez"}, format="json")
        self.assertEqual((r.status_code, r.json()["nombre"]), (201, "Ana Pérez"))
        ruta = f"/api/usuarios/{r.json()['id']}/"
        self.assertEqual(
            self.c.patch(ruta, {"nombre": "Ana María"}, format="json").json()["nombre"], "Ana María")
        # Sin nombre se ve el usuario, y cambiar otra cosa no lo borra.
        self.c.patch(ruta, {"is_active": False}, format="json")
        self.assertEqual(self.c.get(ruta).json()["nombre"], "Ana María")


class UltimoAdministradorTests(TestCase):
    """Nunca queda el sistema sin nadie activo con `admin.personal`."""

    def setUp(self):
        # Sin superusuario: él también cuenta como alguien con el permiso.
        self.jefe = con_rol(User.objects.create_user("ult_jefe", password="x"), "admin")
        self.c = api(self.jefe)
        self.rol_admin = Group.objects.get(name="admin").rol
        asegurar_rol_de_fabrica("mesero")

    def test_no_se_quita_el_permiso_al_ultimo_rol_que_lo_tiene(self):
        sin = [c for c in CODIGOS if c != "admin.personal"]
        r = self.c.patch(f"/api/roles/{self.rol_admin.id}/", {"permisos": sin}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("detalle", r.json())
        self.rol_admin.refresh_from_db()
        self.assertIn("admin.personal", self.rol_admin.permisos)

    def test_no_se_desactiva_ni_se_degrada_al_ultimo(self):
        url = f"/api/usuarios/{self.jefe.id}/"
        self.assertEqual(self.c.patch(url, {"is_active": False}, format="json").status_code, 400)
        self.assertEqual(self.c.patch(url, {"rol": "mesero"}, format="json").status_code, 400)
        self.jefe.refresh_from_db()
        self.assertTrue(self.jefe.is_active)
        self.assertEqual(list(self.jefe.groups.values_list("name", flat=True)), ["admin"])

    def test_con_otro_administrador_si_se_puede(self):
        con_rol(User.objects.create_user("ult_jefa", password="x"), "admin")
        r = self.c.patch(f"/api/usuarios/{self.jefe.id}/", {"is_active": False}, format="json")
        self.assertEqual(r.status_code, 200)

    def test_otro_rol_con_el_permiso_cuenta(self):
        self.c.post("/api/roles/", {"nombre": "Gerente", "permisos": ["admin.personal"]},
                    format="json")
        con_rol(User.objects.create_user("ult_gerente", password="x"), "Gerente")
        sin = [c for c in CODIGOS if c != "admin.personal"]
        r = self.c.patch(f"/api/roles/{self.rol_admin.id}/", {"permisos": sin}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_un_superusuario_activo_cuenta(self):
        User.objects.create_superuser("ult_root", password="x")
        r = self.c.patch(f"/api/usuarios/{self.jefe.id}/", {"rol": "mesero"}, format="json")
        self.assertEqual(r.status_code, 200)


class ParametrosPorPermisoTests(TestCase):
    """Configuración se reparte: propina e impuesto son de `admin.cobro`."""

    def test_quien_solo_administra_cobro_solo_ve_y_crea_parametros_de_cobro(self):
        Parametro.objects.create(
            clave="p-cobro", etiqueta="x", grupo=Parametro.GRUPO_COBRO, valor="1")
        Parametro.objects.create(
            clave="p-sitio", etiqueta="x", grupo=Parametro.GRUPO_IDENTIDAD, valor="1")
        Rol.objects.create(grupo=Group.objects.create(name="Tesorería"), permisos=["admin.cobro"])
        tesorera = con_rol(User.objects.create_user("tesorera", password="x"), "Tesorería")
        cli = api(tesorera)

        datos = cli.get("/api/configuracion/").json()
        filas = datos["results"] if isinstance(datos, dict) else datos  # con o sin paginar
        claves = {p["clave"] for p in filas}
        self.assertIn("p-cobro", claves)
        self.assertNotIn("p-sitio", claves)

        sitio = Parametro.objects.get(clave="p-sitio")
        r = cli.patch(f"/api/configuracion/{sitio.id}/", {"valor": "2"}, format="json")
        self.assertEqual(r.status_code, 404)
        r = cli.post("/api/configuracion/", {
            "clave": "p-nuevo", "etiqueta": "x", "grupo": "identidad", "tipo": "texto", "valor": "1",
        }, format="json")
        self.assertEqual(r.status_code, 403)
