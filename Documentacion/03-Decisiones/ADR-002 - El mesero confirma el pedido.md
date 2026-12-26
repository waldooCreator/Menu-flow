---
tipo: adr
id: ADR-002
estado: aceptada
fecha: 2026-08-21
tags: [seguridad, mesero, flujo]
---

# ADR-002 — El mesero confirma el pedido

**Estado:** Aceptada · **Fecha:** 2026-08-21

## Contexto

En los sistemas de pedido por QR del mercado (me&u, RestoLabs, Jamezz) el cliente pide
**directo desde su telefono al servidor**: no hay mesero de por medio y el pedido va solo a
la cocina. Este proyecto hace algo distinto a proposito, y hay que dejar registrado por que.

## Opciones consideradas

**A. El pedido del cliente entra directo a las estaciones.**
Es el estandar del mercado. Mas rapido, menos personal involucrado.

**B. El mesero escanea el QR y confirma antes de que entre a las estaciones.**
Un paso mas, pero con un humano validando.

## Decision

**Opcion B.** Todo pedido pasa por la confirmacion de un mesero, venga de un QR o armado
desde cero.

## Justificacion

**Es una decision de seguridad, no de comodidad.** El cliente **nunca esta autenticado**.
Sin la confirmacion del mesero quedan abiertos dos fraudes:

1. **Pedido fantasma.** Cualquiera podria generar un QR desde su casa y hacer que un pedido
   aparezca en cocina sin haber pisado el restaurante.
2. **Pedir e irse.** Un cliente podria ordenar en la mesa y marcharse antes de que llegue la
   cuenta, sin que quede registrado quien tomo ese pedido.

Al pasar por el mesero, la venta **siempre queda amarrada a un usuario real y presente**,
que es quien la valida y responde por ella. Eso conecta directamente con el requisito 5 del
proyecto y con [[SPEC-008 - Contabilidad y Auditoria]].

> [!success] Verificado en codigo real (2026-08-24)
> `POST /api/pedidos/confirmar/` exige `IsAuthenticated`. Probado: sin token → **401**; con
> token → crea el pedido y `Pedido.mesero` queda seteado al usuario que confirmo. Los
> endpoints de firmar y verificar (que el cliente anonimo si usa) son publicos a proposito
> — la barrera de seguridad esta exactamente donde debe estar: en la creacion del pedido,
> no en su lectura.

## Consecuencias

**Positivas**
- Toda venta tiene responsable identificable y auditable
- El mesero detecta errores antes de que lleguen a la estacion
- Conserva el rol tradicional del mesero, util para clientes que prefieren pedir en persona

**Negativas / a vigilar**
- Un paso mas en el flujo; el pedido no llega instantaneamente a la estacion
- Se aparta del estandar del mercado, asi que no hay tantas referencias para copiar

## Revisión 2026-12-26 — pedido directo desde la mesa (SPEC-028)

La decisión **sigue siendo la de fábrica**: sin tocar nada, todo pedido pasa por la
confirmación de un mesero. Se agrega una segunda puerta, opcional y apagada al instalar
(`pedido-directo-en-mesa`), que un restaurante puede encender.

**La garantía cambia de momento, no desaparece.** Antes un mesero validaba *cada pedido*;
en pedido directo un mesero **habilita la mesa**: ve a la gente sentada y desde ahí responde
por ella. Contra los dos fraudes de arriba:

1. **Pedido fantasma.** `POST /api/mesas/<codigo>/pedir/` es público, pero el servidor lo
   rechaza (403) si el modo está apagado o la mesa no está habilitada. La habilitación dura
   una visita: se cierra al cobrar, al liberar la mesa o a mano. El QR de la mesa es fijo,
   así que mientras siga habilitada una foto sí serviría para pedir desde afuera: es el
   riesgo que se acepta al encender el modo.
2. **Pedir e irse.** El pedido queda a nombre del mesero de la mesa, que recibe un aviso con
   cada envío. `Pedido.mesero` sigue siendo obligatorio. Si quien la habilitó cerró turno,
   responde el mesero en turno con menos pedidos del día; si no hay nadie en turno, **no se
   recibe el pedido**.

Las dos puertas crean el pedido con la misma función (`pedidos/creacion.py`). Los que entran
directo se reconocen por el prefijo `d-` en `Pedido.codigo_qr`. El domicilio no cambia:
siempre lo confirma un mesero.

## Enlaces

- [[SPEC-028 - Impresoras, mesero de la mesa y pedido directo]]

- [[SPEC-004 - Modulo Mesero]]
- [[SPEC-002 - QR de Pedido]]
- [[Analisis de Competencia]]
