---
tipo: investigacion
fecha: 2026-10-28
specs: [SPEC-026]
tags: [realidad-aumentada, modelo-3d, fotogrametria, viabilidad, investigacion]
---

# Realidad Aumentada de Platos

> Investigado el 2026-10-28. Las versiones se consultaron ese día en npm y PyPI, y se leyó el
> código de `@google/model-viewer` 4.4.0 y de gltf-transform 4.5.1. Cada dato lleva su
> **confianza**: **[V]** está verificado en la fuente citada o en el código; **[I]** es
> inferido; *por verificar* no está confirmado. **Todavía no hay prueba técnica.** La hace la
> etapa 0 del [[SPEC-026 - Plan de implementacion|plan]] de
> [[SPEC-026 - Realidad Aumentada del Plato]], y sus números se agregan aquí. El mismo día, tres
> revisiones críticas corrigieron y ampliaron esta nota (ver
> [[2026-10-28 - Realidad aumentada - estudio, spec y plan]]).

## Conclusión

**Se puede ver un plato sobre la mesa, a tamaño real, desde el navegador y sin instalar
nada**, en Android (WebXR en Chrome, con ARCore) y en iPhone (AR Quick Look, el visor del
sistema). Una sola librería cubre los dos: `<model-viewer>`
([[ADR-010 - Realidad aumentada en el navegador con model-viewer]]). Los modelos salen de
**fotogrametría con el celular**, con apps gratuitas.

**El riesgo no es la tecnología: es el escaneo.** La comida brilla, se derrite y humea, y un
escaneo sin LiDAR no trae su tamaño. Por eso el sistema optimiza solo, muestra las medidas,
deja corregirlas y exige revisar antes de publicar
([[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]).

## 1. Qué hay en 2026 para AR en el teléfono, desde la web

| Camino | Dónde | Cómo | Estado |
|---|---|---|---|
| **WebXR** (`immersive-ar`) | Chrome para Android desde la 79 (detección de superficies desde la 81, capa DOM desde la 83); Samsung Internet | Dentro del navegador. Pide ARCore y un contexto seguro (HTTPS o `localhost`) | [V] MDN/BCD y Google AR |
| **Scene Viewer** | Android, app de Google | Un *intent* con la URL del GLB. Pide ARCore y la app de Google al día | [V] Documentado. **Roto ahora**: #5210, abierto el 2026-10-26 |
| **AR Quick Look** | iOS 12+ (MIME `model/vnd.usdz+zip` desde 12.2) | Un enlace `<a rel="ar">` con un solo `<img>` a un USDZ | [V] WebKit y Apple |
| **WebXR en iPhone** | — | **Safari en iOS no lo implementa**, y todo navegador del iPhone usa su motor | [V] BCD: `version_added: false` |
| **8th Wall** | — | El acceso a la plataforma terminó el 2026-02-28; el alojamiento de lo publicado sigue hasta el 2027-02-28; el motor abierto no trae SLAM | [V] Niantic y Road to VR |

**Precedente en restaurantes:** Replate sirve menús 3D en la web con «gaussian splatting»
[V, fuente secundaria]. No encontramos un precedente de AR de platos a tamaño real que
podamos citar con fuente primaria.

## 2. Hallazgo crítico: el iPhone no tiene WebXR

Es lo mismo que pasó con el escáner del mesero ([[ADR-005 - Escaneo con libreria JS]]): sin
WebXR en Safari, una AR hecha solo con WebXR queda rota en todo iPhone, y en silencio. El
camino del iPhone es **AR Quick Look con un USDZ**. model-viewer lo genera en el teléfono a
partir del GLB cuando no se le da uno [V, código de la 4.4.0].

## 3. Opciones de librería

| Opción | Notas | Veredicto |
|---|---|---|
| **`<model-viewer>` 4.4.0** (Google, Apache-2.0) | Visor 3D y AR por WebXR, Scene Viewer y Quick Look, con USDZ generado. `ar-scale="fixed"` vale para los tres. Pesa unos 289 KB gzip con three r183 (1.069.272 B minificado, sin gzip) [V, medido] | **Elegida** (ADR-010) |
| three.js y WebXR a mano | Sin iPhone, salvo que se reescriba el camino de Quick Look | Descartada |
| 8th Wall | Cierra (ver §1) | Descartada |
| AR.js / MindAR | Marcadores e imágenes, no superficies | Descartada (estudio previo, sin fuente aquí) |
| App nativa | Excluida por la [[Vision del Producto]] | Descartada |
| Servicio de menús AR | Datos fuera de la instancia y un costo por restaurante | Descartada |
| Enlaces directos a los visores | Sin visor 3D en la página y sin WebXR | Descartada |

**model-viewer, datos útiles** [V, salvo lo marcado]:

- **La versión mínima es la 4.4.0** (2026-10-09). La 4.3.x no mostraba el botón de AR en
  Chrome para iOS (#5185, corregido en el PR #5188).
- **Declara `three ^0.183.0` como dependencia par.** `three` no está hoy en el frontend: se
  instala fijo en 0.183.2, porque la última publicada (0.186.1) no entra en ese rango. Una
  copia duplicada hace fallar Quick Look (#5113).
- **El orden por defecto es `ar-modes="webxr scene-viewer quick-look"`.** Gana el primer modo
  que el equipo pueda usar. Firefox para Android nunca recibe Scene Viewer
  (`IS_SCENEVIEWER_CANDIDATE` lo excluye), y Android WebView, el de los navegadores internos de
  otras apps, no tiene WebXR (datos de compatibilidad de MDN).
- **`ar-scale="fixed"`** se traduce a `canScale = false` en WebXR, a `resizable=false` en
  Scene Viewer y a `#allowsContentScaling=0` en Quick Look (bundle, líneas 88573, 88737 y 88793).
  Con una URL `blob:`, que es como llega el USDZ generado, Quick Look ignoraba ese parámetro
  hasta iOS 15.0 (WebKit 226265) y, de la 15.1 a la 15.4, ni siquiera abría el modelo (WebKit
  236069). Las dos cosas se corrigieron en **Safari 15.5**. Con un USDZ servido por `https://`
  el parámetro funcionaba, según quienes reportaron esos fallos.
- **`canActivateAR`, `activateAR()`, `getDimensions()` (en metros) y los eventos `load`,
  `progress`, `error` y `ar-status`.** `failed` solo se dispara cuando se pierde un modo que
  estaba habilitado, que es lo que pasa en el camino de WebXR. **Si en el iPhone falla preparar
  el USDZ, no hay evento**: `activateAR()` rechaza su promesa, y el clic de la ranura la llama
  sin atraparla.
- **El modo de AR se decide de forma asíncrona y sin evento** (en Android espera
  `isSessionSupported`): no hay garantía de que `canActivateAR` esté resuelto cuando llega
  `load`. Se puede observar la clase `enabled` de la ranura del botón, en un shadow root
  abierto.
- **Si WebXR falla una vez** (por ejemplo, porque se negó el permiso de cámara), model-viewer lo
  bloquea para toda la visita con una variable de módulo (`isWebXRBlocked`): solo una recarga
  lo restablece.
- **Gestos por defecto:** `touch-action` vale `none` y la órbita de la cámara llega a π, así
  que se puede mirar el plato desde debajo de la mesa; `max-camera-orbit` lo limita.
- **Ranuras `ar-button` y `exit-webxr-ar-button`** para botones propios. La ranura se oculta
  sola si no hay AR.
- **Decodificadores:**
  - Draco y KTX2 salen por defecto de gstatic, solo si el modelo los usa. Se cambian con
    `self.ModelViewerElement.dracoDecoderLocation` y `ktx2TranscoderLocation`, antes de crear
    el primer elemento.
  - Meshopt viene dentro del paquete y solo se activa si se define `meshoptDecoderLocation`.
  - Lottie sale de jsDelivr, solo para texturas animadas.
- **El entorno de luz por defecto se genera en el equipo, sin red.**
- **Los textos por defecto están en inglés** («View in your space», «Exit AR»). `a11y` acepta
  un JSON con doce posiciones (`front`, `right`, `back`, `left` y sus variantes `upper-` y
  `lower-`) más `interaction-prompt`; las que falten se anuncian en inglés («View from stage
  …»). La región de anuncios trae la etiqueta fija «Live announcements»; como el shadow root
  es abierto, se puede cambiar desde fuera.
- **No consulta `prefers-reduced-motion`** (no aparece en el bundle).
- **Fallos abiertos:** #5210 (Scene Viewer), #5150 (en WebXR, el anillo mínimo de 0,105 m hace
  incómodo manipular objetos pequeños), #5113 y #5118.

## 4. El archivo que entiende cada visor

| Visor | Restricciones | Fuente |
|---|---|---|
| **Scene Viewer** (la guía más estricta) | ≤ 100 k triángulos (ideal 30–50 k), ≤ 10 materiales, texturas ≤ 2048 en PNG o JPG («JPG preferido»), 10 MB recomendados (15 en el validador), **un solo juego de UV**, sin colores de vértice ni *morph targets*, 1 unidad = 1 m, +Y arriba. Extensiones listadas: solo `KHR_materials_unlit` y `KHR_texture_transform` | [V] developers.google.com/ar/develop/scene-viewer |
| **Quick Look con el USDZ generado** (exportador de three r183) | Reescribe **todas** las texturas como PNG. Solo `MeshStandardMaterial`: **omite las mallas con otro material**, como el `MeshBasicMaterial` que da `KHR_materials_unlit`, y el USDZ sale vacío. **Escribe normales (0, 0, 0)** si la malla no trae `NORMAL`. **Falla con KTX2** («setTextureUtils() must be called»). Escribe `metersPerUnit = 1`, así que respeta los metros. Exporta todos los juegos de UV | [V] código de `USDZExporter.js` r183 y bundle 4.4.0; [I] escala |
| **WebXR** (three.js) | Lo que lea `GLTFLoader`, incluidos Draco, meshopt y KTX2 si están configurados | [V] |

**Conclusión técnica [I, confianza alta]:** el servidor debe entregar un GLB **conservador**:
sin Draco, meshopt, cuantización, KTX2 ni WebP; texturas JPEG (PNG solo con alfa) de 2048 px
o menos; unos 50 k triángulos; un material y un juego de UV; sin colores de vértice; materiales
PBR, sin `KHR_materials_unlit`, y normales en toda primitiva. Es lo único que sirve a la vez en
los tres visores y sin CDN. El peso estimado con 50 k triángulos
es de 1 a 1,5 MB de geometría más 0,5 a 1,5 MB por textura de 2048 px [I, media]. **Objetivo:
5 MB; máximo: 10 MB.**

## 5. Cómo se obtienen los modelos: fotogrametría con el celular

| | RealityScan Mobile (Epic) | **KIRI Engine** | Polycam | Object Capture (Reality Composer) |
|---|---|---|---|---|
| Equipos | iOS 16+ y Android 7+ con ARCore; cuenta de Epic | Android 7+, iOS 15+ y web | iOS, Android y web | Solo iPhone 12 Pro o posterior, o iPad Pro de 5.ª generación (LiDAR), con iOS 17+ |
| Gratis | Sí, hasta 300 fotos por escaneo | Plan Basic: 150 fotos, 2 GB por escaneo y exportación sin límite. Pro: USD 17,99 al mes | 150 imágenes por captura; el tope de capturas gratis no es claro | Sí |
| Dónde procesa | En la nube | En la nube, con cola: de minutos a 20–30 min | En la nube | En el equipo |
| Exporta | GLB en Android y OBJ en iOS (dato de la 1.5; *no reconfirmado en la 1.9*) | OBJ, FBX, STL, **GLB**, glTF, USDZ, PLY y XYZ | Gratis, solo .gltf | USDZ |
| Funciones útiles | Object Mode sin fondo, temporizador para base giratoria, recorte con lazo (1.8) y peso del modelo a la vista (1.9) | Auto Object Masking para base giratoria; **medir y reescalar** con dos puntos y una distancia (4.2) | — | **Escala real** por los datos de profundidad |
| Propiedad | «Any lawful purpose»; Epic no adquiere derechos (EULA) | «The 3D scans… belong to each individual user» | *No verificado* (403) | *Sin cláusula revisada* |
| Riesgos | Proyectos atascados en «Processing» y fallos (reseñas de 2025) | Más cola en hora pico en el plan gratuito | El formato de la versión gratis | La app no se actualiza desde la v1.6 (oct-2023) |

**Recomendación [I, media-alta]:** **KIRI Engine en los dos sistemas**, para tener una sola
guía. RealityScan como alternativa en Android. Object Capture solo como modo avanzado en el
iPhone Pro, cuando importa la escala real sin nube. Su USDZ se pasa a GLB con **Blender**
(importa USDZ con sus materiales y exporta glTF 2.0 en .glb) [V, manual de Blender; la
exportación, I]. `usd2gltf` (PyPI 0.3.5) también convierte, pero tiene casos límite y *no
revisamos su licencia*. Reality Converter no sirve: va hacia USDZ, no desde USDZ.

**Qué falla con comida** [V, Apple]: lo reflectante, lo transparente o translúcido, lo que
cambia de forma y lo que es de un solo color liso. La API de KIRI ofrece «Featureless» para
objetos lisos, brillantes o transparentes (plan Pro).

**Escala [V, Apple]:** sin datos de profundidad, el modelo sale sin tamaño real y hay que
reescalarlo. Por eso [[SPEC-026 - Realidad Aumentada del Plato]] muestra las medidas y deja
corregirlas por un eje.

## 6. Guía de captura recomendada

Las fuentes de las buenas prácticas son Apple (Object Capture), Epic (RealityScan), KIRI y
Pix-pro (fotogrametría de comida, 2025). El número de fotos y los tiempos son **inferidos**.

**Qué se necesita:** el celular con KIRI Engine (o RealityScan en Android), una base
giratoria (sirve una manual con marcas cada 15°), una cartulina mate de un solo color, dos
lámparas con difusor o una ventana sin sol directo, una regla, un paño y el plato recién
emplatado.

1. **Prepara el lugar antes de cocinar.** Cartulina detrás y debajo, la base al centro y luz
   suave desde arriba y desde un lado. Sin flash.
2. **Mide con la regla el ancho total de lo que vas a escanear**: de lado a lado por la parte
   más ancha, con el plato de frente, incluido lo que sobresalga (si nada sobresale, es el
   diámetro), y anótalo. El sistema mide la caja que envuelve todo el modelo, eje por eje
   [V, código de `getBounds`]: si se escribe solo el diámetro y algo sobresale, el modelo se
   achica de más.
3. **Emplata como para servir** y limpia el borde: las gotas y las huellas salen en el 3D.
4. **Crea el escaneo en modo foto** (KIRI: Photo Scan; RealityScan: Object Mode) con el
   recorte automático del objeto.
5. **Bloquea enfoque y exposición** (mantén pulsado sobre el plato). Sin zoom.
6. **Primera vuelta** a la altura del plato, algo inclinado: unas 24 fotos, girando 15° cada
   vez. El plato debe ocupar más de la mitad de la pantalla.
7. **Segunda vuelta** a unos 30–45° por encima: otras 24.
8. **Tercera vuelta** casi desde arriba, 24 más, y de 6 a 10 primeros planos. Unas 80 fotos en
   total, que caben en las 150 de KIRI gratis. Termina en unos 10 minutos desde que sirves.
9. **Revisa** que no falten zonas y envía a procesar.
10. **Recorta** la mesa, la base y la cartulina. Deja el plato con su vajilla. Si no es
    redondo, déjalo de frente, con su lado mayor de izquierda a derecha. Si la app lo permite,
    reescala con la medida del paso 2.
11. **Revisa el modelo:** gíralo y busca huecos, manchas o partes «derretidas». Si salió mal,
    repite: no lo publiques.
12. **Exporta en GLB** y súbelo en Administración → Menú → el plato → Modelo 3D. Míralo en 3D
    y en tu mesa antes de publicarlo.

**Cómo exportar:** KIRI Engine → exportar → GLB. RealityScan en Android → GLB (*no
reconfirmado en la 1.9*). Object Capture entrega USDZ: Blender lo importa (Importar → USD) y
lo exporta como glTF 2.0 en un solo archivo (.glb).

**Errores comunes:** flash o sol directo; gente o cosas moviéndose al fondo; un fondo con
dibujos; zoom o un cambio de exposición a mitad de la captura; fotos movidas por girar muy
rápido; pocas fotos desde arriba; vasos, hielo o cubiertos brillantes en el encuadre; no
recortar la base; olvidar la medida.

**Casos difíciles [I, media]:** para las salsas brillantes, luz más difusa y más alta, o un
polarizador de clip. En una sopa, la superficie lisa falla, y la guarnición real (hierbas,
crutones) ayuda. El vidrio y el hielo van a fallar: mejor sacarlos del encuadre. La vajilla
blanca y brillante puede dejar huecos en el borde.

**Inocuidad:** nunca uses sprays de escaneo, talco, maicena ni laca sobre comida que se va a
servir (el spray AESUB es inflamable y no está certificado para alimentos [V, media]). La
«zona de peligro» va de 4 a 60 °C: no más de 2 horas fuera de temperatura segura, o 1 hora
con más de 32 °C [V, USDA].

## 7. El procesamiento con gltf-transform 4.5.1

- **Paquetes [V, npm]:** `@gltf-transform/cli` 4.5.1 (2026-09-28) pide Node 20 o superior y
  trae `sharp ~0.35.3`, `meshoptimizer ~1.2.0`, `draco3dgltf ~1.5.7` y `gltf-validator
  ~2.0.0-dev.3.10`. sharp pide Node 20.9 o superior y trae binarios para Linux x64 (glibc ≥
  2.28 o musl ≥ 1.2.5, con SSE4.2). KTX2 exige instalar aparte KTX-Software (no se usa).
- **Funciones [V, código]:** `getBounds(scene)` (AABB en espacio mundo); `center({pivot:
  "below"})`; `simplify` con `MeshoptSimplifier` (pide `weld()` antes; `ratio` sobre
  índices); `prune()`, que conserva `COLOR_0`; `textureCompress` con sharp (`targetFormat`,
  `resize`, `quality`, `slots`); `clearNodeTransform` y `transformMesh` para hornear una
  transformación; `dequantize` y `uninstance`.
- **El `optimize` del CLI no sirve tal cual [V, código]:** por defecto comprime con meshopt y
  activa `instance`, `palette` y `sparse`.
- **Seguridad [V, código]:** `NodeIO.read(ruta)` y el CLI resuelven las `uri` con
  `path.resolve(base, decodeURIComponent(uri))` y `fs.readFile`, lo que permite leer archivos
  del servidor. `readBinary(bytes)` rechaza los buffers y las imágenes externas
  (`binaryToJSON`). Un *accessor* sin `bufferView` vale «ceros implícitos», así que un `count`
  enorme obliga a reservar memoria: hay que poner topes.
- **El GLB [V, Khronos]:** una cabecera de 12 bytes en little-endian (firma `0x46546C67`,
  versión 2 y longitud total), un bloque JSON obligatorio y a lo sumo un BIN, que va segundo,
  alineados a 4 bytes. Después pueden venir bloques de tipo desconocido, que los lectores
  deben ignorar.
- **gltf-validator 2.0.0-dev.3.10 [V, ISSUES.md y README del paquete]:** trata como error los
  mínimos y máximos mal declarados (`ACCESSOR_MIN_MISMATCH`, `ACCESSOR_MAX_MISMATCH`,
  `ACCESSOR_ELEMENT_OUT_OF_MIN_BOUND`, `ACCESSOR_ELEMENT_OUT_OF_MAX_BOUND`) y las normales que
  no miden 1 (`ACCESSOR_VECTOR3_NON_UNIT`), que no le hacen daño a three.js. Su opción
  `severityOverrides` los baja a aviso. Un bloque de tipo desconocido es solo un aviso.
- **Detalles de la API 4.5.1 [V, código y documentación]:** `Document.clone()` lanza un error
  (se usa `cloneDocument`, de `@gltf-transform/functions`); el decodificador de meshopt exige
  `await MeshoptDecoder.ready` antes de leer; `normals()` genera normales **planas** y desuelda
  la malla; `metalRough()` pasa specular-glossiness a metal y rugosidad; `textureCompress`
  procesa todas las texturas a la vez (`Promise.all`).
- **`node --test <carpeta>`** ya no recorre la carpeta desde Node 21: hace falta un patrón
  (`"pruebas/**/*.test.mjs"`) [V, probado con Node 24.13.1].
- **El USDZ [V, OpenUSD]:** un zip **sin compresión ni cifrado**, con los datos alineados a 64
  bytes y un primer archivo .usda, .usdc o .usd.
- **Tiempo y memoria con un escaneo de 50 a 100 MB:** del orden de 10 a 90 s y de 1 a 3 GB.
  *Por medir en la prueba técnica: no hay cifras oficiales.*

## 8. HTTPS para probar en el teléfono

- `http://<ip>:5173` no es un contexto seguro: **no hay WebXR** [V].
- `tailscale serve` publica HTTPS **solo dentro de la tailnet**, con un certificado de Let's
  Encrypt para `<maquina>.<tailnet>.ts.net`. Pide MagicDNS y activar HTTPS en la consola. El
  nombre queda en los registros públicos de Certificate Transparency [V].
- **Su proxy fija `X-Forwarded-Proto: https`** cuando la conexión es TLS, además de
  `X-Forwarded-Host` [V, `ipn/ipnlocal/serve.go`]. Django lo aprovecha con
  `SECURE_PROXY_SSL_HEADER`. Sin eso, arma las direcciones de `/media` con `http://` y el
  navegador bloquea el GLB por contenido mixto [V, simulado con `django.test.Client`].
- Vite 8 rechaza los hosts que no conoce, salvo localhost y las IP: hace falta
  `server.allowedHosts` [V].
- *Por verificar* en vivo: que el proxy de Vite (`changeOrigin: false`) reenvíe esa cabecera, y
  que la recarga en caliente (WebSocket) pase por `tailscale serve`.
- **Este PC [V]:** el 2026-10-28, `tailscale status --json` (Tailscale 1.104.1) daba el nombre
  `fedora.<tailnet>.ts.net`, MagicDNS activo y ningún dominio de certificado: falta activar
  «HTTPS Certificates» en la consola.
- **En Android, el «DNS privado» del sistema puede impedir que se resuelvan los nombres de
  MagicDNS**, aunque Tailscale esté conectado. Se deja en Automático o Desactivado [fuente
  secundaria: foro de Tailscale].

## 9. Insumos para la Fase 2: captura dentro del panel y reconstrucción

**Cámara en el navegador:**

| Tema | Chrome Android | Safari iOS |
|---|---|---|
| `getUserMedia` | Solo con HTTPS o `localhost` [V] | Igual [V] |
| `ImageCapture.takePhoto` (foto de máxima resolución) | Desde Chrome 59 [V] | Safari 18.4 anuncia la API [V]; caniuse se contradice |
| Bloquear enfoque y exposición | `focusMode` y `exposureMode` [V, media] | Solo `whiteBalanceMode`. *Sin evidencia* de los otros dos |
| Orientación (en qué vuelta va) | Sin permiso [I] | `DeviceOrientationEvent.requestPermission()` con un gesto [V] |

- **Foto movida:** varianza del laplaciano sobre una miniatura de unos 512 px, en un Web Worker,
  con un umbral relativo a la mediana de la sesión. **Exposición:** histograma. [V el método; I
  los parámetros.]
- **Subida:** 80 fotos de 2048 px son de 35 a 120 MB. Hay que subirlas de a una, porque Django
  rechaza más de 100 archivos por petición (`DATA_UPLOAD_MAX_NUMBER_FILES`) [V].

**Reconstrucción:**

| Opción | Datos |
|---|---|
| **API de KIRI Engine** | **Confirmado en la página oficial el 2026-10-28** [V]: «1 credit = $1 USD, with a minimum recharge of 500 credits», cada llamada cuesta 1 crédito (Photo, Featureless o 3DGS), 10 créditos gratis al registrarse, y «The API is still in its testing stage», con costos «subject to change». Admite de 20 a 300 fotos. Guarda los modelos 3 días, y el enlace de descarga dura 60 minutos [V, docs]. *No revisamos el acuerdo de usuario de la API ni si los créditos vencen.* La cifra de USD 1 con recarga mínima de 500 venía de una fuente de terceros: ahora está confirmada |
| Polycam | La API es solo Enterprise (USD 1.200 al año por usuario, mínimo 3), y sirve para acceder a capturas, no para reconstruir [V, media] |
| Luma | Desactivó la subida de capturas en noviembre de 2024 [V, media] |
| Meshy | IA generativa, no fotogrametría: puede inventar detalles del plato [I] |
| RealityScan 2.x de escritorio | Gratis con menos de USD 1 M de ingresos al año. Línea de comandos en Linux (Ubuntu 24.04 o Fedora 39), NVIDIA con 8 GB o más [V]. *Sin verificar* si la licencia permite automatizarlo como servicio |
| COLMAP (BSD) + OpenMVS (AGPL-3.0) | Lo recomendable es CUDA. En CPU, de 10 a 100 veces más lento (76 imágenes: 9.182 s en CPU contra 88 s con CUDA) [V, media] |
| Mac + `PhotogrammetrySession` | macOS 12 o posterior, con Apple silicon [V] |
| GPU alquilada | RunPod RTX 4090 desde USD 0,34 por hora (community) [V] |

**Gaussian splatting:** Khronos publicó el *release candidate* de `KHR_gaussian_splatting` el
2026-02-03 [V], y three.js r186 trae un renderizador propio [V, media]. Pero **AR Quick Look
no lo admite** (respuesta de un ingeniero de Apple en sus foros) [V], y no encontramos
soporte en model-viewer. Sirve, como mucho, para el visor 3D. **Fuera de la Fase 2.**

## 10. Lo que no está verificado

- Los tiempos, la memoria y los pesos reales del procesamiento con escaneos de platos. Los
  mide la etapa 0.
- Si los escaneos de KIRI, RealityScan y Object Capture llegan derechos (+Y arriba, base
  horizontal).
- Si la capa DOM de WebXR funciona dentro de un `<dialog>` modal (caso M21 del plan).
- Si Quick Look exige el MIME exacto para un USDZ propio servido por URL.
- Si Quick Look abre al primer toque cuando preparar el USDZ tarda: la activación del usuario
  podría vencer antes (caso M12).
- Si quitar el visor corta la descarga del modelo en curso.
- Si el botón atrás de Chrome en Android llega al `<dialog>` como `cancel` (CloseWatcher) o al
  historial. La hoja está diseñada para los dos casos.
- Si, en un iOS anterior a 15.5, un USDZ propio servido por `https://` respeta el tamaño fijo
  (lo dicen los reportes de WebKit 226265 y 236069; no hay un equipo así para probarlo).
- Si el USDZ que genera el teléfono respeta la escala horneada en el GLB (se mide con regla en
  el criterio A5).
- La memoria en reposo del procesador.
- La línea base del JavaScript inicial (R2) y cuánto tarda un modelo de 5 MB en red móvil
  (R5): se miden en la etapa 0.
- Si `sudo tailscale set --operator=$USER` hace falta en Tailscale 1.104.
- Si el selector de archivos del iPhone y del Android deja elegir un `.glb` con `accept`.
- El acuerdo de usuario de la API de KIRI, el vencimiento de los créditos y si un escaneo
  fallido consume crédito.
- La licencia de RealityScan de escritorio para automatizarlo, y la de `usd2gltf`.
- Que RealityScan 1.9 siga exportando GLB en Android.
- La propiedad de los escaneos en Polycam y en Reality Composer.
- Si Scene Viewer admite hoy Draco, meshopt o WebP (en 2019 no admitía Draco, #884).

## Fuentes

**model-viewer y three.js**

- [model-viewer — versión 4.4.0](https://github.com/google/model-viewer/releases/tag/v4.4.0) y [todas las versiones](https://github.com/google/model-viewer/releases)
- [Issue #5210 — Scene Viewer roto](https://github.com/google/model-viewer/issues/5210) · [#5150 — objetos pequeños en WebXR](https://github.com/google/model-viewer/issues/5150) · [#5113 — three duplicado y UV de más](https://github.com/google/model-viewer/issues/5113) · [#5185 — botón de AR en Chrome iOS](https://github.com/google/model-viewer/issues/5185) · [#884 — Draco en Scene Viewer (2019)](https://github.com/google/model-viewer/issues/884) · [Discusión #2898 — blob en Chrome iOS](https://github.com/google/model-viewer/discussions/2898)
- [docs.json — atributos de model-viewer](https://github.com/google/model-viewer/blob/master/packages/modelviewer.dev/data/docs.json) · [ARRenderer.ts](https://github.com/google/model-viewer/blob/master/packages/model-viewer/src/three-components/ARRenderer.ts) · [bundle 4.4.0 leído](https://cdn.jsdelivr.net/npm/@google/model-viewer@4.4.0/dist/model-viewer.js)
- [three.js r183 — USDZExporter](https://github.com/mrdoob/three.js/blob/r183/examples/jsm/exporters/USDZExporter.js)
- [Vue — componentes web](https://vuejs.org/guide/extras/web-components.html)

**Plataformas**

- [Google — Scene Viewer](https://developers.google.com/ar/develop/scene-viewer) · [WebXR, requisitos](https://developers.google.com/ar/develop/webxr/requirements) · [Fundamentos de ARCore](https://developers.google.com/ar/develop/fundamentals)
- [MDN — WebXR Device API](https://developer.mozilla.org/en-US/docs/Web/API/WebXR_Device_API) · [datos de compatibilidad](https://github.com/mdn/browser-compat-data/tree/main/api)
- [Apple — WWDC21 10078 (allowsContentScaling)](https://developer.apple.com/videos/play/wwdc2021/10078/) · [AR Quick Look](https://developer.apple.com/documentation/arkit/previewing-a-model-with-ar-quick-look) · [WebKit 236069](https://bugs.webkit.org/show_bug.cgi?id=236069) · [WebKit 226265 — parámetros ignorados con blob](https://bugs.webkit.org/show_bug.cgi?id=226265) · [Foro de Apple — allowsContentScaling con blob](https://developer.apple.com/forums/thread/676598) · [WebKit — AR en Safari para iOS](https://webkit.org/blog/8421/viewing-augmented-reality-assets-in-safari-for-ios/) · [Foro: compartir en iOS 26](https://developer.apple.com/forums/thread/812371)
- [Khronos — KHR_materials_unlit](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_unlit/README.md) · [Chromium — close requests para CloseWatcher y `<dialog>`](https://groups.google.com/a/chromium.org/g/blink-dev/c/jM5au7yYzHM/m/5SWuXPMdAgAJ)
- [OpenUSD — especificación USDZ](https://openusd.org/release/spec_usdz.html) · [Khronos — glTF 2.0, cabecera binaria](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#binary-header)
- [8th Wall — preguntas de la migración](https://www.8thwall.com/docs/migration/faq/) · [Niantic — distribución del motor y código abierto](https://info.nianticspatial.com/blog/8th-wall-update-engine-distribution-and-open-source-plans) · [Road to VR — 8th Wall pasa a código abierto](https://www.roadtovr.com/niantic-webar-platform-8th-wall-open-source/)

**Procesamiento y servidor**

- [gltf-transform 4.5.1 — paquetes](https://github.com/donmccurdy/glTF-Transform/tree/v4.5.1/packages) · [node-io.ts](https://github.com/donmccurdy/glTF-Transform/blob/v4.5.1/packages/core/src/io/node-io.ts) · [Draco](https://gltf-transform.dev/modules/extensions/classes/KHRDracoMeshCompression) · [meshopt](https://gltf-transform.dev/modules/extensions/classes/EXTMeshoptCompression)
- [meshoptimizer — JS](https://github.com/zeux/meshoptimizer/blob/master/js/README.md) · [sharp — instalación](https://github.com/lovell/sharp/blob/main/docs/src/content/docs/install.md)
- [Tailscale — serve](https://tailscale.com/kb/1312/serve) · [comando serve](https://tailscale.com/kb/1242/tailscale-serve) · [activar HTTPS](https://tailscale.com/kb/1153/enabling-https) · [serve.go (cabeceras)](https://github.com/tailscale/tailscale/blob/main/ipn/ipnlocal/serve.go) · [foro: DNS privado de Android y MagicDNS](https://forum.tailscale.com/t/cant-use-magic-dns-or-tailscale-with-android-private-dns-for-name-resolution/3570)
- [Vite — opciones del servidor](https://vite.dev/config/server-options) · [nginx — mime.types](https://github.com/nginx/nginx/blob/master/conf/mime.types) · [nginx — ngx_http_core_module.c (bloques types)](https://github.com/nginx/nginx/blob/master/src/http/ngx_http_core_module.c) · [nginx — add_header](https://nginx.org/en/docs/http/ngx_http_headers_module.html#add_header)
- [glTF-Validator — ISSUES.md](https://github.com/KhronosGroup/glTF-Validator/blob/main/ISSUES.md) · [gltf-transform 4.5.1 — document.ts (clone)](https://github.com/donmccurdy/glTF-Transform/blob/v4.5.1/packages/core/src/document.ts) · [normals.ts](https://github.com/donmccurdy/glTF-Transform/blob/v4.5.1/packages/functions/src/normals.ts)
- [systemd.exec — ProtectSystem](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#ProtectSystem=) · [Node — --max-old-space-size](https://nodejs.org/api/cli.html#--max-old-space-sizesize-in-mib) · [Django — almacenamiento invocable](https://docs.djangoproject.com/en/5.0/topics/files/#using-a-callable) · [Django 6.0 — Tasks](https://docs.djangoproject.com/en/6.0/topics/tasks/)
- [three.js forum — peso máximo de un modelo](https://discourse.threejs.org/t/maximum-3d-model-size-to-load/46077/7) (secundaria)

**Captura**

- [Apple — fotografiar para Object Capture](https://developer.apple.com/documentation/realitykit/capturing-photographs-for-realitykit-object-capture) · [PhotogrammetrySession](https://developer.apple.com/documentation/realitykit/photogrammetrysession) · [Reality Composer en la App Store](https://apps.apple.com/us/app/reality-composer/id1462358802)
- [RealityScan — requisitos](https://dev.epicgames.com/documentation/realityscan-mobile/RealityScan-System-Requirements-and-Installation) · [guía paso a paso](https://dev.epicgames.com/documentation/realityscan-mobile/realityscan-step-by-step-guide) · [EULA](https://www.realityscan.com/eula-mobile) · [notas 1.5](https://forums.unrealengine.com/t/realityscan-1-5-0-release-notes/1914888) · [notas 1.8](https://forums.unrealengine.com/t/realityscan-mobile-1-8-release-notes/2676487) · [1.9](https://www.realityscan.com/release/realityscan-mobile-19-is-now-available) · [CG Channel 1.6](https://www.cgchannel.com/2025/01/check-out-free-android-and-ios-3d-scanning-app-realityscan-1-6) · [Digital Production 1.8](https://digitalproduction.com/2025/11/21/realityscan-mobile-1-8-with-tools-for-on-the-go-scanning/) · [Creative Bloq](https://www.creativebloq.com/3d/realityscan-review-epic-games-free-mobile-app-has-features-i-love-when-its-not-glitching)
- [KIRI — plataformas](https://kiriengine.app/faq/what-platform-is-kiri-engine-on) · [precios](https://www.kiriengine.app/pricing) · [4.0](https://digitalproduction.com/2025/09/13/faster-wider-cleaner-kiri-engine-4-0-drops-mobile-scan-limits/) · [4.2](https://www.renderhub.com/blog/kiri-engine-4-2-introduces-3dgs-to-mesh-3-0-with-major-quality-improvements) · [tiempo de proceso](https://www.kiriengine.app/faq/scan-processing-time) · [proceso local](https://www.kiriengine.app/faq/run-algorithm-locally) · [propiedad](https://www.kiriengine.app/faq/do-i-own-the-3d-scans-i-create) · [Auto Object Masking](https://www.kiriengine.app/faq/what-is-auto-object-masking) · [encuadre](https://www.kiriengine.app/faq/photo-scan-framing-requirements)
- [Polycam — precios](https://poly.cam/pricing) · [Enterprise](https://poly.cam/pricing/enterprise-plan) · [CG Channel 3.0](https://www.cgchannel.com/2022/12/polycam-3-0-released/)
- [Blender — USD](https://docs.blender.org/manual/en/latest/files/import_export/usd.html) · [Blender 3.5](https://developer.blender.org/docs/release_notes/3.5/pipeline_assets_io/) · [usd2gltf](https://pypi.org/project/usd2gltf)
- [Pix-pro — fotogrametría de comida](https://www.pix-pro.com/blog/food-photogrammetry) · [3DJake — spray AESUB](https://www.3djake.ch/de-CH/aesub/transparent-scanningspray) · [USDA — zona de peligro](https://www.fsis.usda.gov/news-events/news-press-releases/usda-urges-consumers-keep-clear-danger-zone-summer)

**Fase 2**

- [KIRI — API](https://www.kiriengine.app/api) · [documentación](https://docs.kiriengine.app) · [retención](http://docs.kiriengine.app/asset-retention/)
- [MDN — getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) · [DeviceOrientationEvent.requestPermission](https://developer.mozilla.org/en-US/docs/Web/API/DeviceOrientationEvent/requestPermission_static) · [Chrome — ImageCapture](https://developer.chrome.com/blog/imagecapture) · [Safari 18.4](https://developer.apple.com/documentation/safari-release-notes/safari-18_4-release-notes) · [W3C — estado de mediacapture-image](https://github.com/w3c/mediacapture-image/blob/main/implementation-status.md)
- [PyImageSearch — detección de foto movida](https://pyimagesearch.com/2015/09/07/blur-detection-with-opencv/) · [Django — DATA_UPLOAD_MAX_NUMBER_FILES](https://docs.djangoproject.com/en/stable/ref/settings/#data-upload-max-number-files)
- [RealityScan de escritorio](https://www.realityscan.com/en-US/download) · [requisitos](https://dev.epicgames.com/documentation/realityscan/hardware-and-software-requirements) · [2.2 con AMD](https://www.cgchannel.com/2026/06/epic-games-releases-realityscan-2-2-with-amd-gpu-support/)
- [COLMAP — licencia](https://colmap.github.io/license.html) · [instalación](https://colmap.github.io/install.html) · [colmap-cl (tiempos)](https://github.com/openphotogrammetry/colmap-cl) · [OpenMVS](https://github.com/cdcseacave/openMVS) · [OpenMVG](https://github.com/openMVG/openMVG) · [Meshroom 2025.1](https://github.com/alicevision/Meshroom/releases/tag/v2025.1.0)
- [RunPod — precios](https://www.runpod.io/pricing) · [Meshy — precios](https://docs.meshy.ai/api/pricing) · [Luma suspendió las subidas](https://radiancefields.com/radiance-field-uploads-suspended-on-luma-ai)
- [Khronos — KHR_gaussian_splatting](https://www.khronos.org/news/permalink/khronos-announces-gltf-gaussian-splatting-extension) · [three.js y splats](https://radiancefields.com/platforms/three-js) · [Spark](https://sparkjs.dev/docs/overview/) · [Foro de Apple — splats en Quick Look](https://developer.apple.com/forums/thread/804604) · [Replate](https://radiancefields.com/replate-serves-up-interactive-3d-menus-with-gaussian-splatting)

## Enlaces

- [[SPEC-026 - Realidad Aumentada del Plato]] y su [[SPEC-026 - Plan de implementacion|plan]]
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]
- [[ADR-005 - Escaneo con libreria JS]]
- [[Viabilidad Tecnica del QR]] — la otra nota de viabilidad, con su prueba técnica
