---
tipo: referencia
actualizado: 2026-10-28
tags: [stack, tecnologias, referencia]
---

# Stack Tecnológico

> [!info] Qué es esto
> Inventario de lo que el proyecto usa hoy, y **para qué se usa cada pieza** — no el
> porqué se eligió (eso vive en [[ADR-006 - Stack Django, Vue y PostgreSQL]] y en los
> demás ADR). Cuando se agregue o cambie una dependencia real, este archivo se
> actualiza junto con el código, no después.

## La regla de fondo

**Django es solo API y permisos — nunca renderiza HTML de negocio.** Todo el
frontend, cliente y paneles internos, vive en Vue y consume `/api/`. Ver
[[ADR-006 - Stack Django, Vue y PostgreSQL]].

## Backend — `backend/`

| Pieza | Versión | Para qué |
|---|---|---|
| [Python](https://www.python.org/) | 3.12.15 | Runtime del backend |
| [Django](https://www.djangoproject.com/) | 5.0.14 | ORM, migraciones, admin de bajo nivel, `django.core.signing` para firmar el QR |
| [Django REST Framework](https://www.django-rest-framework.org/) | 3.15.2 | Toda la API: serializers, viewsets, permisos por rol |
| [django-filter](https://django-filter.readthedocs.io/) | 24.3 | Filtros de query params en los endpoints de listado |
| [django-cors-headers](https://github.com/adamchainz/django-cors-headers) | 4.4.0 | CORS — hoy no hace falta en dev (proxy de Vite, mismo origen), queda listo para cuando frontend y backend vivan en dominios distintos |
| [psycopg 3](https://www.psycopg.org/psycopg3/) (`binary`) | 3.2.3 | Driver de PostgreSQL |
| [Pillow](https://python-pillow.org/) | 11.0.0 | Valida las imágenes que se suben: las de `configuracion.Parametro` (hero, decoración), las fotos de `Plato` y la cabecera de las texturas de un GLB ([[SPEC-026 - Realidad Aumentada del Plato]]) |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | 1.0.1 | Carga `.env` en desarrollo |

**Autenticación:** `TokenAuthentication` de DRF — no JWT, no sesiones de Django para
la API. Permisos cerrados por defecto (`IsAuthenticated`); cada vista pública
declara `AllowAny` explícitamente. Roles (`mesero`, `cajero`, `cocina`, `admin`) son grupos de
Django, comprobados por clases propias en `nucleo/permisos.py`.

**Apps internas** (todas del proyecto, ninguna es una dependencia externa):
`nucleo` (settings, ruteo raíz, permisos, usuarios), `configuracion` (parámetros de negocio,
ver [[SPEC-007 - Administracion y Parametrizacion]]), `menu`, `pedidos`, `estaciones`,
`ventas` (cuenta, caja, turnos, reportes, tiquetes) y `clientes`.

**Excel y tiquetes sin dependencias nuevas:** el `.xlsx` del historial de ventas se arma
a mano con `zipfile` y XML de la biblioteca estándar (`ventas/tiquetes.py`).

## Procesamiento de modelos 3D — `backend/herramientas/modelos3d/`

El optimizador de los modelos 3D de los platos ([[SPEC-026 - Realidad Aumentada del Plato]],
[[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]). Es un script
propio, `procesar-modelo.mjs`, que lanza el procesador de cada instancia
(`manage.py procesar_modelos_3d --esperar`) en un proceso aparte, con tiempo máximo. **Node no
atiende peticiones: Django sigue siendo la única API.** Versiones exactas en su
`package.json`, con `package-lock.json`; se instala con `npm ci` en esa carpeta, y
`MODELO_3D_NODE` del `.env` apunta al Node con el que se instaló.

| Pieza | Versión | Para qué |
|---|---|---|
| [Node.js](https://nodejs.org/) | 24 (mínimo 20.9, por sharp) | Runtime del optimizador, solo en el servidor |
| [glTF Transform](https://gltf-transform.dev/) (`core`, `extensions`, `functions`) | 4.5.1 | Lee el GLB (siempre desde bytes, nunca rutas), lo simplifica, convierte materiales, centra, mide y reescala |
| [meshoptimizer](https://github.com/zeux/meshoptimizer) | 1.2.0 | Baja los triángulos (`simplify`) y lee las entradas con `EXT_meshopt_compression` |
| [sharp](https://sharp.pixelplumbing.com/) | 0.35.5 | Reduce y recodifica las texturas a JPEG o PNG (libvips) |
| [draco3dgltf](https://github.com/google/draco) | 1.5.7 | Solo para **leer** entradas con Draco: el archivo servido nunca lo usa |
| [glTF Validator](https://github.com/KhronosGroup/glTF-Validator) | 2.0.0-dev.3.10 | Revisa la entrada (con excepciones inofensivas) y la salida (sin excepciones) |

Sus pruebas: `npm test` en esa carpeta (`node --test`, sobre modelos fabricados en memoria).

## Frontend — `frontend/`

| Pieza | Versión | Para qué |
|---|---|---|
| [Node.js](https://nodejs.org/) | 24 | Runtime de desarrollo/build |
| [Vue 3](https://vuejs.org/) | 3.5 | Todo el frontend, `<script setup>` |
| [Vite](https://vitejs.dev/) | 8.2 | Dev server y build; proxy a Django para `/api` y `/media` (sin CORS, funciona igual desde el celular) |
| [Vue Router](https://router.vuejs.org/) | 4.6 | Rutas + guardia por rol (mesero no entra a cocina, cocina no entra a mesero, ninguno al admin) |
| [Pinia](https://pinia.vuejs.org/) | 4.0 | Estado global: carrito, sesión |
| [Tailwind CSS](https://tailwindcss.com/) | v4 (`@tailwindcss/vite`) | Estilos. Sin `tailwind.config.js`: los tokens del bloque `@theme` apuntan a variables CSS, y esas variables las escribe `aplicarTemaCliente()` en tiempo de ejecución — así la paleta de cada restaurante no exige recompilar |
| [Axios](https://axios-http.com/) | 1.19 | Cliente HTTP hacia `/api/` |
| [qrcode](https://github.com/soldair/node-qrcode) | 1.5 | Genera la imagen del QR del pedido (lado cliente) y la del QR a un plato en 3D para los equipos sin AR |
| [model-viewer](https://modelviewer.dev/) (Google) | 4.4.0 (exacta) | Muestra el modelo 3D del plato y abre la AR: WebXR en Android, AR Quick Look en el iPhone. Se descarga solo al pedirlo (al tocar el ícono de AR), en su propio chunk. Ver [[ADR-010 - Realidad aumentada en el navegador con model-viewer]] |
| [three.js](https://threejs.org/) | 0.183.2 (exacta) | El motor 3D de model-viewer, que lo pide como dependencia par (`^0.183.0`). Debe haber una sola copia (`npm ls three`): con dos, falla Quick Look. Se actualizan juntos |
| [qr-scanner](https://github.com/nimiq/qr-scanner) (Nimiq) | 1.4 | Lee el QR con la cámara del mesero — corre en Web Worker. Elegida sobre la API nativa `BarcodeDetector` porque Safari/iOS no la implementa, ver [[ADR-005 - Escaneo con libreria JS]] |
| [Chart.js](https://www.chartjs.org/) | 4.5 | Los gráficos de la pantalla Reportes ([[SPEC-018 - Reportes de Venta]]) |
| [jsQR](https://github.com/cozmo/jsQR) | 1.4 | Lee el QR desde una imagen subida (`<input type="file">`) — camino alterno cuando no hay cámara |

## Base de datos

| Pieza | Versión | Para qué |
|---|---|---|
| [PostgreSQL](https://www.postgresql.org/) | 16 (imagen `postgres:16-alpine`) | Una base **por restaurante** (ADR-003), sin importar el motor en instancias futuras — hoy todas corren Postgres |

En desarrollo corre por Docker Compose (`docker-compose.yml`, raíz del repo):
solo levanta la base de datos — Django y Vite corren nativos, no
contenerizados todavía. El puerto y las credenciales salen de `.env`, sin
`container_name` fijo, para que varias instancias del sistema (una por
restaurante) convivan en el mismo VPS sin chocar nombres.

## Cómo encajan las piezas

```
Cliente (navegador) ──► Vue (frontend/) ──► /api/ ──► Django + DRF (backend/) ──► PostgreSQL
                              │                              │
                         Tailwind v4                   TokenAuthentication
                         (tema por variables CSS)       + permisos por rol
```

- El **QR del pedido** lo firma el backend con `django.core.signing` (no HMAC
  manual): el texto codificado lleva firma y vigencia (6 horas por defecto),
  así no hace falta guardar cada QR en la base — ver [[ADR-001 - QR autocontenido y firmado]].
- Las **notificaciones** (cliente → mesero → cocina) van por *polling*: la campana
  cada 3 segundos, el tablero de cocina cada 5, no WebSockets — Django Channels queda como mejora futura, no
  bloqueante hoy (ver [[SPEC-006 - Notificaciones]]).
- La configuración pública (`configuracion.Parametro`) se sirve con caché de
  60 segundos en memoria de proceso — corto a propósito, para que un cambio
  hecho desde otro proceso (otro worker, un comando de management) converja
  solo sin quedar servido "viejo" para siempre.
- Los **modelos 3D** (`.glb` y el `.usdz` propio) se sirven desde `/media/platos/modelos/`
  con un nombre único por versión, así que se pueden guardar en caché para siempre. El
  navegador los pide solo al abrir el visor, nunca con el menú
  ([[SPEC-026 - Realidad Aumentada del Plato]]).

## Qué NO usa este proyecto (y por qué importa saberlo)

- **Sin framework de CSS aparte de Tailwind** — nada de Bootstrap ni CSS a mano
  en los componentes nuevos (el `prototipo/` histórico sí tiene CSS plano,
  pero es referencia, no código en producción).
- **Sin JWT** — se usa `TokenAuthentication` simple de DRF.
- **Sin Django Channels todavía** — el tiempo real es *polling*.
- **Sin cola de tareas (Celery, RQ)** — el único trabajo en segundo plano, optimizar los
  modelos 3D, lo hace un procesador propio por instancia con la cola en la base
  ([[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]).
- **Sin app nativa ni SDK de AR de pago** — la realidad aumentada corre en el navegador con
  model-viewer ([[ADR-010 - Realidad aumentada en el navegador con model-viewer]]).
- **Sin CDN en tiempo de ejecución** — el visor lo sirve cada instancia, y sus decodificadores
  (Draco, KTX2, Lottie) apuntan a la propia instancia en vez de a gstatic o jsDelivr: el modelo
  que entrega el servidor nunca los necesita.
- **Sin pasarela de pagos ni facturación electrónica** — fuera de alcance del
  proyecto (ver `CLAUDE.md` en la raíz del repo).
- **Sin impresión de comandas** — todo pedido llega a cocina por mensaje dentro de la
  app. Lo único imprimible es el tiquete de venta ([[SPEC-016 - Tiquete de Venta]]).

## Enlaces

- [[ADR-006 - Stack Django, Vue y PostgreSQL]]
- [[ADR-001 - QR autocontenido y firmado]]
- [[ADR-003 - Una base de datos por restaurante]]
- [[ADR-005 - Escaneo con libreria JS]]
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]
- [[SPEC-007 - Administracion y Parametrizacion]]
- [[Inicio]]
