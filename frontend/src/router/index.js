import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { anotarAtras, tomarAtras } from "../lib/capas";
import { GRUPOS } from "../lib/navegacion";
import { PERMISOS_ADMIN, PERMISOS_AJUSTES, cumple } from "../lib/permisos";

/**
 * La pantalla de entrada de cada quien (SPEC-027 §2): la primera que su rol
 * permite, en este orden. Cocina sigue entrando a su tablero; quien
 * atiende mesas, al salón; y un rol a la medida («Solo caja») entra directo
 * a lo suyo.
 */
const ORDEN_DE_INICIO = [
  "mesero-salon", "mesero-escaner", "mesero-caja", "estacion-tablero", "admin-configuracion",
];

/** Un rol sin ninguna pantalla llega aquí, no a un bucle de redirecciones. */
export const SIN_PANTALLAS = "sin-pantallas";

/** Las secciones hechas solo de parámetros del sitio comparten una vista. */
const parametros = () => import("../views/admin/ajustes/AjustesParametros.vue");

/** Una sección de Ajustes: `/admin/<id>`, de nombre `admin-<id>`. */
function seccionAjustes(id, component, meta = {}) {
  return {
    path: id,
    name: `admin-${id}`,
    component,
    meta: { permiso: PERMISOS_AJUSTES[id], seccion: id, ...meta },
  };
}

// Antes de crear el enrutador: así este aviso llega primero que el suyo y las
// guardias ya saben que el cambio de página lo pidió el botón «Atrás».
const historial = createWebHistory();
historial.listen(anotarAtras);

const router = createRouter({
  history: historial,
  routes: [
    {
      path: "/",
      name: "cliente-menu",
      component: () => import("../views/ClienteMenu.vue"),
    },
    {
      // La carta de quien está en una mesa (SPEC-029). El QR impreso no apunta
      // aquí sino a `/m/<codigo>`, que atiende el servidor: entrega el pase y
      // manda acá. Esta dirección, sola, no sienta a nadie.
      path: "/mesa",
      name: "cliente-mesa",
      component: () => import("../views/ClienteMenu.vue"),
    },
    {
      path: "/mesero",
      name: "mesero-escaner",
      component: () => import("../views/mesero/MeseroEscaner.vue"),
      meta: { permiso: "servicio.pedidos" },
    },
    {
      // Turno de caja (SPEC-014): abrir, movimientos y cuadre.
      path: "/mesero/caja",
      name: "mesero-caja",
      component: () => import("../views/mesero/MeseroCaja.vue"),
      meta: { permiso: "caja.turnos" },
    },
    {
      // El libro de caja (SPEC-014): que entro y salio, con filtros, y el
      // traslado entre cajas. Separado del turno porque se consulta en otro
      // momento — el turno se abre y se cierra, el libro se revisa.
      path: "/mesero/libro",
      name: "mesero-libro",
      component: () => import("../views/mesero/MeseroLibro.vue"),
      meta: { permiso: "caja.libro" },
    },
    {
      // Activos liquidos (SPEC-020): cuanta plata hay ahora y donde. El Libro
      // dice como se llego ahi; esta pantalla dice donde se quedo.
      path: "/mesero/activos",
      name: "mesero-activos",
      component: () => import("../views/mesero/MeseroActivos.vue"),
      meta: { permiso: "caja.libro" },
    },
    {
      // Historial de ventas (SPEC-015): que se vendio, cuando y por que
      // medio. Nada que ver con la DIAN — es el historial interno.
      path: "/mesero/ventas",
      name: "mesero-ventas",
      component: () => import("../views/mesero/MeseroVentas.vue"),
      meta: { permiso: "caja.libro" },
    },
    {
      // Los cuatro reportes de venta (SPEC-018), con graficos.
      path: "/mesero/reportes",
      name: "mesero-reportes",
      component: () => import("../views/mesero/MeseroReportes.vue"),
      meta: { permiso: "caja.libro" },
    },
    {
      // Directorio de clientes (SPEC-019). Se crean solos al confirmar un
      // domicilio; aqui se consultan, corrigen y borran.
      path: "/mesero/clientes",
      name: "mesero-clientes",
      component: () => import("../views/mesero/MeseroClientes.vue"),
      meta: { permiso: "caja.clientes" },
    },
    {
      // Cuentas por cobrar (SPEC-013): lo servido y no pagado.
      path: "/mesero/cuentas",
      name: "mesero-cuentas",
      component: () => import("../views/mesero/MeseroCuentas.vue"),
      meta: { permiso: ["servicio.pedidos", "caja.cobrar"] },
    },
    {
      // Registro de pedidos en curso y edición de los ya enviados (SPEC-011).
      path: "/mesero/pedidos",
      name: "mesero-pedidos",
      component: () => import("../views/mesero/MeseroPedidos.vue"),
      meta: { permiso: "servicio.pedidos" },
    },
    {
      // Vista de salón (SPEC-012): estado de ocupación de las mesas.
      path: "/mesero/salon",
      name: "mesero-salon",
      component: () => import("../views/mesero/MeseroSalon.vue"),
      meta: { permiso: "servicio.salon" },
    },
    {
      // Camino B (SPEC-004): el mesero arma el pedido desde cero cuando el
      // cliente no usó la app.
      path: "/mesero/pedido",
      name: "mesero-pedido",
      component: () => import("../views/mesero/MeseroPedido.vue"),
      meta: { permiso: "servicio.pedidos" },
    },
    {
      path: "/estacion",
      name: "estacion-tablero",
      component: () => import("../views/estacion/EstacionTablero.vue"),
      meta: { permiso: "cocina.tablero" },
    },
    {
      // Un rol al que el administrador no le encendió ninguna pantalla.
      path: "/sin-pantallas",
      name: SIN_PANTALLAS,
      component: () => import("../views/SinPantallas.vue"),
      meta: { sesion: true },
    },
    {
      path: "/admin/login",
      name: "admin-login",
      component: () => import("../views/admin/AdminLogin.vue"),
    },
    {
      // Ajustes (SPEC-027 §6): un marco con la columna de secciones y cada
      // sección como ruta hija, `/admin/<seccion>`. `destinoNav` deja la
      // entrada «Ajustes» de la barra lateral marcada en todas ellas.
      path: "/admin",
      component: () => import("../views/admin/ajustes/AjustesMarco.vue"),
      meta: { permiso: PERMISOS_ADMIN, destinoNav: "admin-configuracion" },
      children: [
        {
          // `/admin` solo: la lista de secciones en el celular; en PC el
          // marco abre la primera sección.
          path: "",
          name: "admin-configuracion",
          component: { render: () => null },
        },
        seccionAjustes("cobro", () => import("../views/admin/AdminCobro.vue")),
        seccionAjustes("contacto", parametros),
        seccionAjustes("personal", () => import("../views/admin/AdminUsuarios.vue")),
        seccionAjustes("roles", () => import("../views/admin/ajustes/AjustesRoles.vue")),
        seccionAjustes("menu", () => import("../views/admin/AdminMenu.vue")),
        seccionAjustes("zonas", () => import("../views/admin/ajustes/AjustesZonas.vue")),
        seccionAjustes("estaciones", () => import("../views/admin/AdminEstaciones.vue")),
        seccionAjustes("impresoras", () => import("../views/admin/ajustes/AjustesImpresoras.vue")),
        seccionAjustes("identidad", parametros, { vistaPrevia: true }),
        seccionAjustes("portada", parametros, { vistaPrevia: true }),
        seccionAjustes("textos", parametros),
        seccionAjustes("realidad-aumentada", parametros),
        seccionAjustes("operacion", parametros),
        // Historial de turnos y cuadres (SPEC-014). En el panel de admin a
        // proposito: el cajero no audita su propio cuadre — misma separacion
        // que el sistema que se va a reemplazar.
        seccionAjustes("turnos", () => import("../views/admin/AdminTurnos.vue")),
        // Rutas de antes de Ajustes (SPEC-007): siguen sirviendo los enlaces
        // guardados y los que hay en otras pantallas. /admin/menu,
        // /admin/estaciones, /admin/cobro y /admin/turnos no cambiaron.
        { path: "mesas", name: "admin-mesas", redirect: { name: "admin-zonas" } },
        { path: "usuarios", name: "admin-usuarios", redirect: { name: "admin-personal" } },
        { path: ":resto(.*)*", redirect: { name: "admin-configuracion" } },
      ],
    },
  ],
});

/** ¿La ruta `to` (o la de ese nombre) está permitida? Cuenta toda la cadena: el marco y la sección. */
function permitida(destino, permisos) {
  const ruta = typeof destino === "string" ? router.resolve({ name: destino }) : destino;
  return ruta.matched.every((r) => cumple(permisos, r.meta.permiso));
}

/**
 * El nombre de la pantalla de entrada para estos permisos. Si ninguna de
 * las del orden cabe, la primera de la barra lateral que sí (alguien con
 * solo «Libro, ventas y reportes»); si nada, la pantalla que lo explica.
 */
export function inicioDe(permisos) {
  const candidatas = [
    ...ORDEN_DE_INICIO,
    ...GRUPOS.flatMap((g) => g.destinos.map((d) => d.ruta)),
  ];
  return candidatas.find((nombre) => permitida(nombre, permisos)) ?? SIN_PANTALLAS;
}

/**
 * Guardia por permisos (SPEC-027 §2; antes, por rol desde 2026-08-25): cada
 * ruta dice qué permiso la abre (`meta.permiso`) y quien no lo tiene vuelve
 * a su pantalla de entrada. El backend aplica lo mismo en la API — esto es
 * la mitad visible.
 */
// Los permisos guardados envejecen: el administrador cambia un rol, o una
// versión nueva trae una pantalla más. Se piden de nuevo una vez por visita,
// sin hacer esperar; si no hay señal, sigue valiendo lo guardado.
let perfilRepasado = false;

/**
 * «Atrás» con algo abierto encima —una hoja, el menú, una pregunta— lo cierra
 * y deja la pantalla donde estaba, como en cualquier app del teléfono. (Donde
 * hay cambios sin guardar responde antes `useGuardiaAlSalir`.)
 */
router.beforeEach(() => tomarAtras() !== "capa");

router.beforeEach(async (to) => {
  const auth = useAuthStore();
  const protegida = to.matched.some((r) => r.meta.permiso || r.meta.sesion);

  if (!protegida && to.name !== "admin-login") return;
  // Se recuerda a dónde iba: quien abre un enlace guardado, o se le venció la
  // sesión, entra y llega ahí.
  const entrar = { name: "admin-login", query: { volver: to.fullPath } };
  if (!auth.autenticado) return to.name === "admin-login" ? undefined : entrar;

  // Sesión de antes de los roles a la medida (perfil sin `permisos`): se
  // pide el perfil una vez. Si el token ya no sirve, a iniciar sesión.
  if (!auth.perfilAlDia) {
    try {
      await auth.refrescarPerfil();
    } catch {
      auth.cerrarSesion();
      return to.name === "admin-login" ? undefined : entrar;
    }
  } else if (!perfilRepasado) {
    auth.refrescarPerfil().catch(() => {});
  }
  perfilRepasado = true;

  const inicio = inicioDe(auth.permisos);

  // Con sesión abierta, el login lleva a la pantalla de entrada.
  if (to.name === "admin-login") return { name: inicio };

  // «Sin pantallas» solo tiene sentido para quien de verdad no tiene ninguna.
  if (to.name === SIN_PANTALLAS) return inicio === SIN_PANTALLAS ? undefined : { name: inicio };

  if (!permitida(to, auth.permisos)) return { name: inicio };
});

export default router;
