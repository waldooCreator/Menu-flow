---
tipo: adr
id: ADR-010
estado: propuesta
fecha: 2026-10-28
specs: [SPEC-026, SPEC-003]
tags: [realidad-aumentada, navegador, compatibilidad, ios, android, modelo-3d]
---

# ADR-010 — Realidad aumentada en el navegador con model-viewer, no con una app ni con WebXR a mano

**Estado:** Propuesta · **Fecha:** 2026-10-28

## Contexto

[[SPEC-026 - Realidad Aumentada del Plato]] pide que el cliente vea un plato en 3D desde el
menú y, con la cámara, **sobre su mesa y a tamaño real**, en Android y en iPhone. El cliente
es anónimo y llega por el QR de la mesa: no va a instalar nada, y la
[[Vision del Producto]] deja fuera las aplicaciones nativas («Todo corre en navegador»).

Lo que la solución tiene que cumplir sale de las decisiones del autor del 2026-10-28:

- un **visor 3D dentro de la página**, que se gire y se acerque con los dedos (decisión 6);
- AR **siempre a tamaño real**, sin pellizcar para escalar (decisión 7);
- en un PC o un teléfono sin AR, **el visor 3D y un QR** (decisión 8): hay que saber si el
  equipo puede o no;
- en iPhone, un **USDZ generado por el visor**, con uno propio como plan B (decisión 10).

Además, cada restaurante es una instancia aparte ([[ADR-003 - Una base de datos por restaurante]],
[[SPEC-009 - Portabilidad Multi-restaurante]]): nada puede depender de una cuenta o de un
servicio de terceros por restaurante. Y el menú debe seguir cargando rápido en 4G
([[SPEC-003 - Menu del Cliente]]).

## El hallazgo

**Safari en iOS no implementa WebXR**, y no hay anuncio de que vaya a hacerlo (en los datos de
compatibilidad de MDN, `XRSystem` figura sin soporte en Safari iOS). Como **todos los
navegadores del iPhone usan el motor de Safari**, una AR hecha solo con WebXR queda
**completamente rota en cualquier iPhone**. Es el mismo argumento de
[[ADR-005 - Escaneo con libreria JS]].

En el iPhone, el único camino web es **AR Quick Look**: un enlace `<a rel="ar">` hacia un
archivo USDZ, que abre el visor del sistema. En Android hay dos: **WebXR** dentro de Chrome
(pide ARCore y HTTPS) y **Scene Viewer**, la app de Google, que se abre con un *intent*. La
solución tiene que cubrir los dos sistemas sin escribir cada camino a mano.

## Opciones consideradas

**A. `<model-viewer>` (Google).** Un componente web, con licencia Apache-2.0, versión 4.4.0 del
2026-10-09. Trae el visor 3D (cámara, gestos, póster, carga diferida y eventos `load`,
`progress`, `error` y `ar-status`) y abre la AR por WebXR, Scene Viewer o Quick Look según el
equipo. Sin `ios-src`, **genera el USDZ en el propio teléfono** a partir del GLB. Un solo
atributo, `ar-scale="fixed"`, fija el tamaño en los tres caminos: en el código 4.4.0 se traduce
a `canScale = false` en WebXR, a `resizable=false` en el *intent* de Scene Viewer y a
`#allowsContentScaling=0` en Quick Look. `canActivateAR` dice si el equipo puede, aunque lo
decide de forma asíncrona y sin avisar con un evento. En contra: pesa unos 289 KB gzip con
three r183 dentro; fija `three ^0.183.0` como dependencia par; sus textos vienen en inglés; no
mira `prefers-reduced-motion`; un fallo de WebXR bloquea la AR para toda la visita; y tiene
fallos abiertos (#5210, #5150, #5113).

**B. three.js y WebXR, escritos a mano.** Control total. Pero no llega al iPhone: habría que
escribir también el camino de Quick Look (exportar a USDZ y armar el enlace `rel="ar"`), más
la detección de superficies, la colocación, el retículo, los gestos y la accesibilidad. Es
reescribir y mantener lo que model-viewer ya mantiene, durante meses.

**C. 8th Wall (Niantic).** El acceso a la plataforma terminó el 2026-02-28, y el alojamiento
de los proyectos publicados sigue solo hasta el 2027-02-28. El motor que se liberó como
código abierto no trae SLAM, que queda como binario. Para un producto, es un callejón sin
salida.

**D. AR.js o MindAR.** Siguen marcadores o imágenes impresas, no detectan superficies. Habría
que pegar un marcador en cada mesa, y la escala real sobre una mesa cualquiera no es su
modelo. *(Descartado en el estudio previo; sin fuente enlazada en esta nota.)*

**E. Una app nativa (ARKit, ARCore).** La mejor AR posible, pero la Visión la excluye, y pedir
que un cliente anónimo instale una app rompe el flujo de entrar por QR.

**F. Un servicio de menús en AR.** Aloja los modelos y los datos fuera de la instancia, cobra
por restaurante y no se integra con el menú ni con el carrito. Va contra la regla de una
instancia por restaurante y contra la parametrización.

**G. Enlaces directos a los visores del sistema, sin librería** (`<a rel="ar">` a un USDZ y
el *intent* de Scene Viewer). Pesa casi nada, pero no hay visor 3D en la página (decisión 6),
no hay WebXR, y exige un USDZ hecho en el servidor para cada plato (la decisión 10 lo deja
como opcional).

## Decisión

**A.** `@google/model-viewer` **4.4.0** con `three` **0.183.2**, ambos con versión exacta,
cargados con `import()` **solo cuando el cliente toca el ícono de AR** (o entra por el QR de un
plato, que ya es pedirlo). La configuración:

- `ar-modes="webxr quick-look"`, `ar-scale="fixed"` y `ar-placement="floor"` (sirve para
  cualquier superficie horizontal, no solo el piso);
- `ar` solo donde el tamaño fijo funciona: en un iOS anterior a 15.5, solo si el plato tiene
  USDZ propio;
- `camera-controls`, `touch-action="none"` (un dedo sobre el visor gira el plato; la hoja se
  desplaza fuera del visor) y `max-camera-orbit="auto 90deg auto"` (la cámara no baja de la
  mesa); sin `auto-rotate` ni `xr-environment`;
- `ios-src` solo cuando el plato tiene USDZ propio (decisión 10);
- botones propios en las ranuras `ar-button` («Ver en tu mesa») y `exit-webxr-ar-button`,
  con textos de configuración. El de `ar-button` llama él mismo a `activateAR()` y atrapa su
  error, porque en el iPhone un fallo al preparar el USDZ no dispara `ar-status`;
- el atributo `a11y` en español, con las doce posiciones que lee model-viewer, y la etiqueta
  de su región de anuncios cambiada desde fuera (su shadow root es abierto);
- si el equipo tiene AR lo dice model-viewer: se observa la clase de su ranura del botón y se
  lee `canActivateAR`, en vez de leerlo una sola vez al cargar;
- las direcciones de los decodificadores de Draco, KTX2 y Lottie
  (`self.ModelViewerElement.dracoDecoderLocation`, `ktx2TranscoderLocation` y
  `lottieLoaderLocation`, definidas antes de importar) apuntan a la propia instancia, y no se
  copian: el GLB servido nunca los necesita (ADR-011). Si un modelo comprimido se colara,
  fallaría en local en vez de llamar a un CDN. Meshopt queda sin activar: sin
  `meshoptDecoderLocation`, un GLB con meshopt no carga.

El formato que se entrega es **GLB**, producido como dice
[[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]], más un **USDZ
opcional**.

## Justificación

- **Es el único camino al iPhone sin escribirlo a mano.** Quick Look con el USDZ generado en el
  teléfono cumple la decisión 10 sin hacer USDZ en el servidor.
- **El tamaño fijo es una sola propiedad,** y se respeta en los tres caminos (revisado en el
  código de la 4.4.0, no solo en la documentación).
- **El visor 3D viene incluido.** Cubre el PC y los equipos sin AR (decisión 8), y
  `canActivateAR`, leído cuando cambia la ranura del botón, dice cuándo mostrar el QR.
- **Se carga cuando se pide.** El componente se registra al importarse, y Vite lo separa en su
  propio *chunk*: quien no abre el 3D no paga nada.
- **Es mantenible.** Apache-2.0, de Google, con versiones de 2024 a 2026 (de la 4.0 a la 4.4).
  La 4.4.0 corrige el botón de AR que no aparecía en Chrome para iOS (PR #5188).
- **No llama a nadie.** Las direcciones de los decodificadores son configurables, el entorno
  de luz por defecto se genera en el equipo sin red, y meshopt no se activa.
- **Sin Scene Viewer, a propósito.**
  - Está roto ahora mismo: el *intent* falla por cambios en la app de Google (#5210, abierto el
    2026-10-26; el mantenedor espera la solución en una actualización de esa app).
  - No permite saber si el teléfono tiene ARCore: en un Android sin AR mostraría un botón que
    no lleva a la mesa, y la decisión 8 pide el QR.
  - Descarga el modelo otra vez, dentro de la app de Google.
  - Su respaldo escribe `#model-viewer-no-ar-fallback` y llama a `history.back()`, que podría
    cerrar la hoja.
  - WebXR cubre Chrome y Samsung Internet, porque los dos caminos piden ARCore. Lo que se
    pierde son los navegadores de Android sin WebXR que model-viewer sí mandaría a Scene
    Viewer: sobre todo los navegadores internos de apps como Instagram o Facebook, que usan
    Android WebView, sin WebXR. Firefox para Android no se pierde: model-viewer nunca le
    ofrece Scene Viewer (lo excluye en su código). Esos equipos reciben el QR.

## Consecuencias

**Positivas**

- Un solo componente para el cliente y para la vista previa del panel: el administrador ve lo
  mismo que verá el cliente.
- AR en Android y en iPhone, el 3D en el PC, y el QR donde no hay AR.
- El iPhone no necesita un USDZ hecho en el servidor.
- Sin CDN ni servicios externos al mirar un plato.

**Negativas / a vigilar**

- **Pesa unos 289 KB gzip**, unas 3,4 veces todo el JavaScript que el cliente carga hoy (unos
  85 KB). Solo puede cargarse al tocar el ícono, nunca con el menú.
- **`three` queda atado a 0.183.x** por la dependencia par. Debe haber una sola copia (con dos,
  falla Quick Look: #5113), y se actualizan juntos.
- **WebXR exige HTTPS.** En desarrollo, `tailscale serve`; en producción, un certificado real
  (sin spec todavía).
- **Los textos por defecto están en inglés** («View in your space», «Exit AR»). Se reemplazan
  con las ranuras, con `a11y` (las posiciones que falten se anuncian en inglés, «View from
  stage …») y con la etiqueta de la región de anuncios, que trae «Live announcements» fijo.
- **No respeta `prefers-reduced-motion`.** Lo resuelve Vue: sin `auto-rotate` y con
  `interaction-prompt="none"`.
- **Fallos abiertos que importan aquí:** #5150 (en WebXR cuesta manipular objetos de menos de
  un metro), #5113, #5118 (rugosidad incorrecta en iPhone después de cambiar texturas) y #5210.
- **iOS anterior a 15.5:** con el USDZ generado, que es una URL `blob:`, Quick Look ignora el
  tamaño fijo hasta la 15.0 (WebKit 226265) y no abre el modelo de la 15.1 a la 15.4 (WebKit
  236069); las dos cosas se corrigieron en Safari 15.5. Esos equipos se tratan como sin AR,
  salvo que el plato tenga USDZ propio, servido por `https://`, donde el parámetro sí
  funcionaba.
- **Un fallo de WebXR bloquea la AR de Android para toda la visita** (una variable de módulo,
  `isWebXRBlocked`). Reintentar exige recargar la página, y el carrito vive solo en memoria
  ([[SPEC-002 - QR de Pedido]]): el aviso de cámara avisa antes de perderlo.
- **En el iPhone, un fallo al preparar el USDZ no dispara `ar-status: failed`**: solo rechaza la
  promesa de `activateAR()`. Y si Quick Look abre pero no carga el archivo, la página no se
  entera.
- **La detección de AR depende del marcado interno de la 4.4.0** (la clase de la ranura del
  botón), igual que la etiqueta de la región de anuncios. Se revisan en cada actualización.
- **La app de Google en iOS (GSA)** queda excluida por model-viewer: recibe el QR.
- **El USDZ se genera en cada toque**, y el exportador de three convierte las texturas a PNG.
  Cuesta tiempo y memoria en el iPhone. Se acota con `ar-usdz-max-texture-size` y con texturas
  de 2048 px o menos; el USDZ propio es el plan B.
- **El GLB tiene que ser conservador**: sin Draco, meshopt, KTX2, WebP ni
  `KHR_materials_unlit`. Un GLB con KTX2 rompe la exportación a USDZ, y el exportador omite
  las mallas que no son `MeshStandardMaterial`: un plato `unlit` saldría vacío en el iPhone.
  Si faltan las normales, las escribe en cero. Lo garantiza el servidor (ADR-011).
- **`customElements.define` se ejecuta sin protección**, así que la importación se hace una sola
  vez, memorizada en `frontend/src/lib/visor3d.js`.
- **Hay que probar la capa de WebXR dentro de `<dialog>`** en el Android (caso M21 del plan).
- **Puede haber cambios de aspecto entre versiones** (la 4.0 cambió el *tone mapping* por
  defecto). La versión es exacta, y cada actualización repasa la matriz de dispositivos.

> [!warning] No es una app, y no cambia el pedido
> Quick Look y Scene Viewer son visores **del sistema** que abre el navegador: el cliente no
> instala nada, así que la exclusión de apps nativas de la Visión se mantiene. Esta decisión
> afecta solo **cómo se ve** un plato: el carrito, el QR del pedido y los precios no cambian.

## Enlaces

- [[SPEC-026 - Realidad Aumentada del Plato]] y su [[SPEC-026 - Plan de implementacion|plan]]
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]
- [[ADR-005 - Escaneo con libreria JS]] — el mismo hallazgo sobre Safari en iOS
- [[Realidad Aumentada de Platos]] — la investigación, con las fuentes
- [[SPEC-003 - Menu del Cliente]]
- [[Vision del Producto]]
