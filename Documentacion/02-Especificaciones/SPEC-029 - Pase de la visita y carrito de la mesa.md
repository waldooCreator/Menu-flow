---
tipo: spec
id: SPEC-029
estado: implementada
actualizado: 2026-12-28
tags: [qr, mesa, seguridad, pedido-directo, carrito, cliente]
---

# SPEC-029 — Pase de la visita y carrito de la mesa

> [!success] Aprobada por el autor el 2026-12-28
> Descartó el código de 4 números y los nombres: el pase se gana solo por leer el QR.

## El problema

1. El QR impreso es un enlace fijo. Quien lo abrió un día puede, desde su casa y otro día,
   llamar al mesero o pedir a una mesa que esté habilitada para **otra gente**: el pedido
   cae en la cuenta de ellos.
2. Cada celular de la mesa arma y envía su propio pedido. Los clientes quieren armar uno solo
   entre todos y enviarlo una vez.

## A. El pase de la visita

- El QR impreso (`/m/<codigo>`) ya no es la página: es la puerta. Lo atiende el servidor, que
  entrega un **pase** a ese celular (una galleta que la página no puede leer) y manda a `/mesa`.
- `/mesa` sola no sirve. Es lo que queda en la pestaña, en el historial y en lo que se comparta:
  quien la abre sin pase ve «Escanee el QR de su mesa», con **«Pedir a domicilio»** (la carta
  general) y «Solo ver la carta».
- El pase **muere** al cobrar la cuenta, al liberar la mesa o al pasar `pase-duracion-horas` (4
  de fábrica, en Ajustes › Operación). Volver a habilitar la mesa cuenta el tiempo otra vez.
- Muerto el pase no se puede agregar, pedir ni llamar al mesero, y sale el mismo aviso.
- Escanear otra vez en la misma visita conserva el pase: no se pierde lo agregado.
- Si se van sin pedir, la mesa sigue libre pero sus celulares siguen adentro: en Salón sale «Hay
  celulares conectados con el QR de esta mesa» con el botón «Ya se fueron».
- «Deshacer» tras liberar por error (hasta 10 minutos) devuelve la visita con su carrito, el mesero y
  el permiso. Una visita cobrada no se reabre.
- El tiempo cuenta otra vez cuando llega alguien nuevo a una mesa sin habilitar o cuando un mesero
  les toma un pedido. Regenerar el QR de una mesa saca a quienes entraron con el anterior.
- Al vencer por tiempo, la mesa deja de estar habilitada: una olvidada no queda abierta.
- El QR impreso no cambia: no hay que reimprimir. Domicilio tampoco cambia.
- **Límite aceptado por el autor:** una foto del QR leída desde otra parte es, para el servidor,
  un escaneo igual a los demás. Solo podría pedir si el mesero tiene esa mesa habilitada en ese
  momento, y saldría como un comensal más en el carrito, a la vista de la mesa.

## B. El carrito de la mesa

- Con pedido directo, los celulares de la mesa comparten **un carrito**. Cada quien agrega
  desde el suyo y a los demás les aparece en pocos segundos.
- Mientras la mesa no esté habilitada, lo escogido queda en el celular y pasa al carrito de la
  mesa al habilitarla.
- Lo de cada quien sale aparte: «Comensal 1», «Comensal 2»…, en el orden en que empezaron a
  agregar. No se piden nombres. El número es el mismo toda la visita.
- Cada persona cambia cantidades e indicaciones de lo suyo. **Cualquiera puede quitar lo de
  otra persona**, con «Deshacer»; a ella le avisa y puede devolverlo.
- **Cualquiera puede enviar.** Antes se confirma: «Va a enviar el pedido de toda la mesa: 7
  platos de 3 personas». Sale **un solo pedido**; a los demás les dice que no tienen que enviar
  nada. El carrito queda vacío para otra ronda.
- Si el carrito cambió mientras alguien confirmaba, no se envía: se avisa y se confirma otra vez.
- Si a alguien se le quedó algo sin subir por mala señal cuando otro envió, se le dice cuál: queda
  para el pedido siguiente, y lo que sí fue no se vuelve a pedir.
- Dos «Enviar» a la vez producen un solo pedido.
- Los platos iguales con las mismas indicaciones salen juntos en la comanda.
- El comentario para la cocina es de cada persona (una alergia no puede borrarla otro celular);
  en el pedido van los de quienes piden algo.
- Al terminar la visita el carrito se borra. Pases y carritos se eliminan del todo a las 24 h.
- Con el pedido directo apagado, o en domicilio, el carrito sigue siendo de cada celular.

## Contratos de la API

El pase va en la galleta `pase_mesa` (`HttpOnly`, `SameSite=Lax`; en la base solo su huella). Sin
uno vigente de esa mesa → 403 `{detalle, codigo: "visita_terminada"}`.

- `GET /m/<codigo>` → 302 a `/mesa` con la galleta y `no-store`; código desconocido →
  `/mesa?aviso=desconocida`. **El proxy del servidor tiene que mandar `/m/*` a Django.**
- `GET /api/visita/` → `{codigo, nombre, zona}` de la mesa de ese celular.
- `GET /api/mesas/<codigo>/pedido-directo/?version=N` → `{activo, habilitado, carrito}`. `carrito`
  es `null` si no aplica o si sigue en la versión `N`.
- `POST /api/mesas/<codigo>/carrito/ {renglones?: [{plato, cantidad, observaciones, nota}],
  comentario?}` → `carrito`. Cantidades **absolutas** y solo de lo mío: repetirlo no duplica.
  `cantidad: 0` quita.
- `POST /api/mesas/<codigo>/carrito/quitar/ {renglon}` y `.../devolver/ {renglon}` → `carrito`.
- `carrito`: `{version, yo, comensales: [{id, numero}], renglones: [{id, comensal, plato, nombre,
  precio, disponible, cantidad, observaciones, nota}], comentarios: [{comensal, texto}],
  quitados: [{id, comensal, plato, nombre, por, en}], ultimo_envio: {pedido, total, comensal, en,
  mio: [{plato, cantidad}]} | null}`.
- `POST /api/mesas/<codigo>/pedir/ {clave: uuid, version}` → 201 `{pedido, mesa, total, carrito}`; misma
  `clave` → 200 con el mismo; 409 `agotado` (con `platos`), 409 `cambio` o `vacio` (con
  `carrito`); 403 `no_habilitada` | `visita_terminada`.
- `POST /api/mesas/<codigo>/llamar/` exige el pase.
- `POST /api/mesas/<codigo>/estado/ {estado, revertir?}`; el salón agrega `visita_abierta` por mesa.

Cambia de SPEC-028 §C: `pedir/` ya no recibe los platos; salen del carrito guardado.

## Dependencias

[[SPEC-001 - QR de Mesa]] · [[SPEC-012 - Vista de Salon y Estado de Mesas]] ·
[[SPEC-028 - Impresoras, mesero de la mesa y pedido directo]]
