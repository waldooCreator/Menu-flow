"""
Catálogo de permisos (SPEC-027, sección 2).

Fijo en código y no en la base: cada código lo consulta una vista concreta,
así que un permiso inventado desde el panel no protegería nada. Lo que sí
vive en la base es QUÉ códigos tiene cada rol (`nucleo.models.Rol`).

El nombre y la explicación son para la pantalla «Roles y permisos»: van en
lenguaje de restaurante, no de programador.
"""

# (código, grupo, nombre, explicación). El orden es el de la pantalla.
CATALOGO = (
    ("servicio.pedidos", "Servicio", "Tomar pedidos",
     "Usar el escáner, tomar pedidos, editarlos, entregarlos y ver los pedidos activos y las cuentas abiertas."),
    ("servicio.salon", "Servicio", "Ver el salón",
     "Ver el salón y en qué estado está cada mesa."),
    ("servicio.salon.cambiar", "Servicio", "Cambiar el estado de las mesas",
     "Marcar una mesa como libre, ocupada o por limpiar."),
    ("servicio.llamados", "Servicio", "Atender llamados",
     "Recibir los avisos cuando un cliente llama al mesero o pide la cuenta, y marcarlos como atendidos."),
    ("caja.turnos", "Caja", "Turnos de caja",
     "Abrir y cerrar turnos, registrar ingresos y gastos y consignar el efectivo."),
    ("caja.cobrar", "Caja", "Cobrar cuentas",
     "Cobrar una cuenta y dejar la mesa libre. También deja cerrar el turno de otra persona."),
    ("caja.libro", "Caja", "Libro, ventas y reportes",
     "Ver el libro de caja, el historial de ventas, los tiquetes, los reportes y cuánta plata hay."),
    ("caja.clientes", "Caja", "Clientes",
     "Ver y editar el directorio de clientes y sus cuentas por cobrar."),
    ("cocina.tablero", "Cocina", "Tablero de la estación",
     "Ver las comandas de la estación, prepararlas y marcar platos agotados."),
    ("admin.sitio", "Administración", "Datos del negocio y apariencia",
     "Cambiar el nombre, el horario, el contacto, los colores, las imágenes y los textos del sitio."),
    ("admin.menu", "Administración", "Carta",
     "Crear y editar platos, categorías, promociones y sus modelos 3D."),
    ("admin.mesas", "Administración", "Zonas y mesas",
     "Crear, mover y desactivar zonas y mesas, e imprimir sus códigos QR."),
    ("admin.estaciones", "Administración", "Estaciones de cocina",
     "Crear y editar las estaciones (cocina, bar, postres…) a las que llegan las comandas."),
    ("admin.impresoras", "Administración", "Impresoras",
     "Agregar y probar impresoras, decir en cuál sale cada papel y conectar el computador que imprime."),
    ("admin.personal", "Administración", "Personal, roles y permisos",
     "Crear usuarios, cambiarles el rol o la clave, y decidir qué puede hacer cada rol."),
    ("admin.cobro", "Administración", "Medios de pago y gastos",
     "Medios de pago y sus saldos, propina e impuesto, categorías de gasto y observaciones rápidas."),
    ("admin.turnos", "Administración", "Historial de turnos",
     "Revisar todos los turnos cerrados y sus cuadres: es la auditoría de caja."),
)

CODIGOS = tuple(c[0] for c in CATALOGO)
_ORDEN = {codigo: i for i, codigo in enumerate(CODIGOS)}


def ordenar(codigos):
    """Sin repetidos, solo códigos del catálogo y en el orden de la pantalla."""
    return sorted({c for c in codigos if c in _ORDEN}, key=_ORDEN.__getitem__)


def _con_prefijo(*prefijos):
    return tuple(c for c in CODIGOS if c.startswith(prefijos))


# --- Roles de fábrica ------------------------------------------------------
# Equivalen EXACTAMENTE a lo que cada rol podía hacer antes de SPEC-027 (la
# regla de la spec: ningún rol de fábrica pierde ni gana acceso al migrar).
#
# El mesero de fábrica trae `caja.cobrar` porque el parámetro que lo decidía
# («meseros-pueden-cobrar») arrancaba encendido. Si el restaurante lo tenía
# apagado, la migración le deja SOLO servicio.*: con el parámetro en «no» el
# mesero tampoco veía turnos, libro ni clientes (todas esas vistas pedían
# poder cobrar), así que darle caja.turnos/libro/clientes sería ganar acceso.
SERVICIO = _con_prefijo("servicio.")
CAJA = _con_prefijo("caja.")

PERMISOS_DE_FABRICA = {
    "admin": CODIGOS,
    "cajero": SERVICIO + CAJA,
    "mesero": SERVICIO + CAJA,
    "cocina": ("cocina.tablero",),
}
PERMISOS_MESERO_SIN_COBRO = SERVICIO

# Nombre para mostrar de los roles de fábrica: el `Group` se sigue llamando
# «mesero», «cajero»… porque el resto del sistema (y el frontend) los
# reconoce por ese nombre.
ETIQUETAS_DE_FABRICA = {
    "admin": "Administrador",
    "cajero": "Cajero",
    "mesero": "Mesero",
    "cocina": "Cocina",
}

DESCRIPCIONES_DE_FABRICA = {
    "admin": "Todo el sistema: configuración, personal, caja y servicio.",
    "cajero": "Caja completa y todo lo del mesero.",
    "mesero": "Toma pedidos y atiende el salón.",
    "cocina": "Solo el tablero de su estación.",
}

# Orden en que se elige el rol «principal» cuando alguien tiene varios.
ORDEN_ROLES = {"admin": 0, "cajero": 1, "mesero": 2, "cocina": 3}


def como_lista():
    """El catálogo para la API: una fila por permiso, en orden de pantalla."""
    return [
        {"codigo": codigo, "grupo": grupo, "nombre": nombre, "explicacion": explicacion}
        for codigo, grupo, nombre, explicacion in CATALOGO
    ]
