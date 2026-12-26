---
tipo: spec
id: SPEC-027
estado: aprobada
actualizado: 2026-12-10
tags: [salon, mesas, zonas, roles, permisos, llamado, push, pwa, configuracion, diseno]
---

# SPEC-027 — Salón por zonas, roles a la medida, llamado al mesero y Ajustes

> [!success] Aprobada por el autor el 2026-12-10
> Una sola spec para cinco piezas que se construyen juntas. Facturación DIAN: descartada
> por el autor (2026-12-10), no se hará.

## Propósito

Que MenúFlow sirva tal cual a un restaurante o cafetería de verdad: un salón con pisos y
terrazas, personal con permisos exactos, clientes que llaman al mesero desde la mesa y un
panel de configuración que se entienda y aproveche la pantalla.

## Pedido del autor (2026-12-10, resumido)

1. Llamar al mesero: sin pedido, a cualquiera; con pedido, solo al que lo tomó.
2. Distinguir si el cliente entró por el QR de una mesa («Mesa X») o por el enlace general
   («Domicilio»); en domicilio el carrito va directo a datos de entrega → QR → WhatsApp.
3. Mesas por zonas («Primer piso», «Segundo piso»…) en una sola pantalla, rápida para el
   trabajador.
4. Roles a la medida con permisos por pantalla y acción (p. ej. alguien que solo ve mesas).
5. Rediseño completo de Configuración: aprovechar el ancho, moderna, fácil, estilo Apple.

Respuestas del autor: si el mesero del pedido ya no tiene turno, la llamada pasa a
cualquiera. Avisos al teléfono con Web Push (PWA instalable, sin App Store). HTTPS de
prueba con Tailscale.

---

## 1. Zonas

- Modelo `Zona` (app `pedidos`): `nombre` (único, 40), `orden` (entero), `activa`.
- `Mesa.zona` → FK a `Zona` (`PROTECT`), y `Mesa.orden` (entero) dentro de la zona.
- Migración de datos: crea «Salón principal» y le asigna todas las mesas existentes.
- Una zona con mesas no se borra; se desactiva (igual que las mesas). Zona vacía sí se borra.
- API admin (permiso `admin.mesas`): CRUD de zonas, reordenar zonas, mover mesa de zona y
  reordenar mesas (`PATCH` con `zona` y `orden`).
- El salón (`listarSalon`) devuelve las zonas activas en orden, cada una con sus mesas
  activas en orden, y por mesa su llamado pendiente si lo hay (`llamado: {id, motivo,
  creado, destinatario_nombre} | null`).
- `poblar_demo`: «Primer piso», «Segundo piso», «Terraza».

## 2. Roles y permisos a la medida

### Modelo
- El rol sigue siendo un `Group` de Django (los usuarios ya están en grupos). Se agrega
  `Rol` (app `nucleo`), `OneToOne` con `Group`: `descripcion`, `permisos` (lista JSON de
  códigos del catálogo), `es_sistema` (los 4 de fábrica: no se borran, sí se editan).
- Un usuario tiene **un** rol (como hoy en el panel). El superusuario pasa por todo.
- `tiene_permiso(usuario, codigo)` en `nucleo/permisos.py` y `TienePermiso("codigo")`
  (fábrica de `BasePermission`). Varias vistas aceptan cualquiera de varios códigos.

### Catálogo (fijo en código, con nombre y explicación para la pantalla)

| Grupo | Código | Qué deja hacer |
|---|---|---|
| Servicio | `servicio.pedidos` | Escáner, tomar y ver pedidos activos |
| Servicio | `servicio.salon` | Ver el salón y el estado de las mesas |
| Servicio | `servicio.salon.cambiar` | Cambiar el estado de una mesa |
| Servicio | `servicio.llamados` | Recibir y atender llamados de las mesas |
| Caja | `caja.turnos` | Abrir y cerrar turnos, ingresos y gastos |
| Caja | `caja.cobrar` | Cobrar cuentas |
| Caja | `caja.libro` | Libro de caja, ventas y reportes |
| Caja | `caja.clientes` | Clientes y cuentas por cobrar |
| Cocina | `cocina.tablero` | Tablero de la estación |
| Administración | `admin.sitio` | Datos del negocio, apariencia y textos |
| Administración | `admin.menu` | Carta: platos, categorías, promociones |
| Administración | `admin.mesas` | Zonas, mesas y sus QR |
| Administración | `admin.estaciones` | Estaciones de cocina |
| Administración | `admin.personal` | Usuarios, roles y permisos |
| Administración | `admin.cobro` | Medios de pago, categorías de gasto, observaciones |
| Administración | `admin.turnos` | Historial y auditoría de turnos |

Los códigos exactos por vista los fija la implementación leyendo qué usa hoy cada vista;
la regla es que **ningún rol de fábrica pierda ni gane nada** al migrar.

### Migración (sin cambio de comportamiento)
- admin → todos. cajero → servicio.*, caja.*. mesero → servicio.*, caja.turnos, caja.libro,
  caja.clientes, y `caja.cobrar` **solo si** el parámetro «meseros-pueden-cobrar» estaba en
  sí. cocina → cocina.tablero.
- El parámetro «meseros-pueden-cobrar» se retira: ahora es el permiso `caja.cobrar` del rol.
- Los permisos actuales (`EsMesero`, `PuedeCobrar`, `IsAdminUser`, `EsCocina`…) se
  reemplazan por `TienePermiso`. `is_staff` deja de ser la puerta del panel.

### API
- `GET /api/auth/perfil/` agrega `permisos: [...]` y `rol_nombre`; conserva `rol`/`roles`.
- `GET /api/roles/catalogo/`, CRUD `/api/roles/` (permiso `admin.personal`). No se puede
  dejar al sistema sin nadie con `admin.personal` (ni quitándoselo al último rol que lo
  tiene en uso ni desactivando al último usuario con él).

### Frontend
- Las rutas llevan `meta.permiso` en vez de `meta.roles`. Inicio de cada quien: la primera
  pantalla permitida en este orden: salón, pedidos, caja, tablero, ajustes.
- La barra lateral muestra solo lo permitido; un grupo sin nada permitido no aparece.

## 3. Origen del cliente: mesa o domicilio

- Entrar por `/m/<codigo>` fija la mesa (ya existe en `carrito.fijarMesa`) y se recuerda en
  `sessionStorage` mientras dure la visita. Entrar por `/` sin mesa = domicilio.
- Barra inferior fija, translúcida, siempre visible: «Mesa 7 · Primer piso» con el botón
  **Llamar al mesero**, o «Domicilio» con un icono de moto/casa.
- Domicilio: el carrito **no pregunta** «en el local o a distancia»: va directo al
  formulario de entrega → QR → compartir por WhatsApp (flujo existente de SPEC-002/019).
- Mesa: el carrito va directo al QR «en el lugar», como hoy.

## 4. Llamado al mesero

- Modelo `Llamado` (app `pedidos`): `mesa`, `pedido` (null), `motivo` (`atencion` |
  `cuenta`), `destinatario` (usuario, null = cualquiera), `estado` (`pendiente` |
  `atendido` | `cancelado`), `creado`, `atendido_por`, `atendido_en`.
- **Regla de destino:** si la mesa tiene un pedido abierto (no anulado, no cobrado) con
  mesero asignado **y ese mesero tiene turno abierto**, el destinatario es él. Si no, nadie
  (cualquiera con `servicio.llamados`).
- `POST /api/mesas/<codigo>/llamar/` (público, por código de mesa, `{motivo}`): idempotente;
  si ya hay uno pendiente de esa mesa devuelve ese. Límite: 1 por mesa cada 20 s (429).
  Mesa inactiva o código inválido → 404.
- `GET /api/mesas/<codigo>/llamado/` (público): estado del último llamado para que el
  cliente vea «Avisamos a tu mesero» → «Ya viene».
- `GET /api/llamados/` (permiso `servicio.llamados`): pendientes dirigidos a mí o a
  cualquiera. `POST /api/llamados/<id>/atender/`.
- Al crearse: Web Push al destinatario, o a todos los suscritos con `servicio.llamados` si
  es para cualquiera.
- El cliente ve dos botones en una hoja: «Llamar al mesero» y «Pedir la cuenta».
- El mesero, con la app abierta: aviso en pantalla con sonido corto y vibración (sondeo
  cada 3 s, como las notificaciones existentes); el salón marca la mesa «Llamando» o
  «Pide la cuenta», arriba de su zona.

## 5. App instalable y avisos (PWA + Web Push)

- `manifest.webmanifest` (nombre y colores del restaurante, iconos 192/512 y maskable,
  `display: standalone`, `start_url: /mesero`), `service worker` propio (sin librería de
  caché: solo `push` y `notificationclick`, que abre/enfoca la pantalla del salón).
- Backend: `SuscripcionPush` (usuario, endpoint único, p256dh, auth, creada). Llaves VAPID
  en `.env` (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`), comando
  `generar_llaves_push`. Envío con `pywebpush`; suscripción con 404/410 se borra. El envío
  no bloquea la respuesta al cliente más de 2 s.
- Frontend: tarjeta «Avisos en este teléfono» (activar / probar / desactivar). En iPhone
  sin instalar, explica en tres pasos cómo agregarla a la pantalla de inicio.
- Requiere HTTPS: en desarrollo, `tailscale serve`.

## 6. Ajustes (rediseño de Configuración)

- Una sola entrada «Ajustes» en la barra lateral. Dentro, estilo Ajustes de Apple:
  - **PC/tablet:** columna izquierda con las secciones (icono + nombre), contenido a la
    derecha usando el ancho; formularios en dos columnas (explicación | control) y listas
    en cuadrícula.
  - **Celular:** la lista de secciones es la primera pantalla; cada sección se abre encima
    con «‹ Ajustes» para volver.
- Secciones: **Negocio** (Cobro y pagos · Horario y contacto · Personal · Roles y permisos)
  · **Carta y salón** (Menú · Zonas y mesas · Estaciones) · **Apariencia** (Identidad ·
  Portada y galería · Textos) · **Avanzado** (Realidad aumentada · Operación · Turnos).
- Los parámetros de «Sitio» se reparten por su `grupo` en esas secciones.
- **Un solo «Guardar cambios»** por sección en una barra flotante que aparece solo con
  cambios, dice cuántos, y trae «Descartar». Salir con cambios sin guardar pregunta.
- Apariencia con vista previa en vivo (miniatura del sitio que cambia al editar colores,
  tipografías y portada).
- URL: `/admin/<seccion>`; las rutas viejas (`/admin/menu`, `/admin/mesas`…) siguen
  funcionando.

## 7. Lenguaje visual (estilo Apple) — vale para todo lo nuevo

- **Respuesta inmediata:** todo botón responde al presionar (`:active` escala 0,97, 100 ms).
- **Movimiento con resorte** amortiguado (sin rebote) para hojas, paneles y barras:
  `--ease-resorte` con `linear()`; aparecen y se van por el mismo camino y desde su origen.
  Rebote suave solo en lo que se arrastra.
- **Materiales:** barras y hojas flotantes translúcidas (`backdrop-filter: blur(20px)
  saturate(180%)`), el contenido pasa por debajo; borde superior claro de 1 px.
- **Listas agrupadas** (como Ajustes): tarjetas redondeadas de 14–16 px, separadores finos,
  filas de 52 px mínimo, el control alineado a la derecha.
- **Tipografía:** títulos grandes con tracking negativo (−0,02em), cuerpo cerca de 0;
  jerarquía por peso y tamaño; espacios en `rem`.
- **Estados por color y texto**, nunca solo color.
- `prefers-reduced-motion`: fundidos cortos en vez de deslizamientos;
  `prefers-reduced-transparency`: superficies sólidas.
- Sin desplazamiento lateral a 360 px; objetivos táctiles de 44 px.

## Fuera de alcance

Facturación electrónica DIAN (descartada), pago mixto, dividir cuenta, App Store.

## Dependencias

[[SPEC-001 - Mesas]] · [[SPEC-002]] · [[SPEC-006]] · [[SPEC-007]] · [[SPEC-012]] ·
[[SPEC-014 - Turno de Caja y Cajas de Fondos]] · [[SPEC-019]] · [[SPEC-021 - Navegacion del Personal]]
