<script setup>
/**
 * Personal del restaurante (SPEC-007): meseros y cocina. Hasta hoy,
 * contratar a alguien exigía la terminal del servidor.
 *
 * Deliberadamente simple: nombre, usuario, clave, rol, activo. El nombre
 * («Ana Pérez») es lo que ve el equipo; el usuario, con lo que entra. La clave la fija y
 * restablece el administrador en persona — sin correos de recuperación,
 * que es como funciona un restaurante real.
 *
 * No hay borrar: toda venta tiene un responsable (regla del proyecto), así
 * que quien se va se DESACTIVA — no entra más, pero su historial queda.
 *
 * SPEC-027: es la sección «Personal» de Ajustes, una tarjeta por persona.
 * El rol se elige entre TODOS los de «Roles y permisos» — los cuatro de
 * fábrica y los que haya creado el restaurante —, y si un cambio dejaría al
 * sistema sin nadie que administre al personal, el servidor lo rechaza y
 * aquí se dice por qué, junto a la persona.
 */
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import {
  listarUsuarios, guardarUsuario, restablecerClave, listarRoles,
} from "../../api/administracion";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import AjustesAviso from "../../components/ajustes/AjustesAviso.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { preguntar, useAviso } from "../../lib/ajustes";
import { errorDe as leerError } from "../../lib/impresoras";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();

const usuarios = ref([]);
const roles = ref([]);
const cargando = ref(true);
const errorCarga = ref("");
const { mensaje, avisar } = useAviso();
// El error de cada tarjeta, a la vista junto a la persona (p. ej. «nadie más
// podría administrar al personal»): un aviso que se va solo no alcanza.
const errorDe = reactive({});

/** Para una persona nueva se sugiere «Mesero», el rol más común. */
const rolSugerido = computed(() => (roles.value.find((r) => r.nombre === "mesero") ?? roles.value[0])?.id ?? "");
const nuevo = ref({ nombre: "", username: "", password: "", rol: "" });
const cambiandoClave = ref(null); // id
const claveNueva = ref("");

/** «Mesero» para un rol de fábrica, su propio nombre para uno a la medida. */
const apodo = (u) => u.nombre || u.username;

/** «AP» de «Ana Pérez»; las dos primeras letras si es un solo nombre. */
function iniciales(u) {
  const palabras = apodo(u).trim().split(/\s+/);
  return palabras.length > 1 ? palabras[0][0] + palabras[1][0] : palabras[0].slice(0, 2);
}

const nombreDeRol = (r) => (r.es_sistema ? r.etiqueta : r.nombre) || r.nombre;

async function cargar() {
  try {
    const [lista, deRoles] = await Promise.all([listarUsuarios(), listarRoles()]);
    // Primero quienes trabajan aquí; los que ya no entran, al final.
    usuarios.value = lista.sort((x, y) => y.is_active - x.is_active || apodo(x).localeCompare(apodo(y), "es"));
    roles.value = deRoles;
    // El rol elegido pudo borrarse en «Roles» mientras tanto.
    if (!deRoles.some((r) => r.id === nuevo.value.rol)) nuevo.value.rol = rolSugerido.value;
    errorCarga.value = "";
  } catch (e) {
    if (cargando.value || errorCarga.value) errorCarga.value = leerError(e, "Intente de nuevo en un momento.");
    else avisar(leerError(e, "No se pudo actualizar la lista."), true);
  } finally {
    cargando.value = false;
  }
}

const campoNombre = ref(null);
const creando = ref(false);
const errorNuevo = ref("");
const campoMalo = ref(""); // cuál hay que corregir

/** El formulario queda al final: con diez personas, hay que ir a buscarlo. */
async function irAAgregar() {
  const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  await nextTick();
  campoNombre.value?.scrollIntoView({ behavior: quieto ? "auto" : "smooth", block: "center" });
  campoNombre.value?.focus({ preventScroll: true });
}

async function crear() {
  const { nombre, username, password, rol } = nuevo.value;
  if (creando.value) return;
  errorNuevo.value = "";
  const falta = !username.trim() ? "username" : password.length < 6 ? "password" : "";
  if (falta) {
    errorNuevo.value = falta === "username" ? "Escriba el usuario con el que va a entrar." : "La clave necesita al menos 6 caracteres.";
    campoMalo.value = falta;
    document.getElementById(falta === "username" ? "nuevo-usuario" : "nueva-clave")?.focus();
    return;
  }
  creando.value = true;
  try {
    const creado = await guardarUsuario(null, { nombre: nombre.trim(), username: username.trim(), password, rol });
    nuevo.value = { nombre: "", username: "", password: "", rol: rolSugerido.value };
    await cargar();
    avisar(`${apodo(creado)} ya puede entrar como «${creado.username}». Entréguele la clave en persona.`);
  } catch (e) {
    errorNuevo.value = leerError(e, "No se pudo agregar.");
    campoMalo.value = Object.keys(e.response?.data ?? {})[0] ?? "";
  } finally {
    creando.value = false;
  }
}

/* --- Cambiar el nombre ----------------------------------------------------- */

const cambiandoNombre = ref(null); // id
const nombreNuevo = ref("");
const guardandoFicha = ref(false); // el nombre o la clave, uno a la vez

async function abrirNombre(u) {
  cambiandoClave.value = null;
  cambiandoNombre.value = u.id;
  nombreNuevo.value = u.nombre;
  delete errorDe[u.id];
  await nextTick();
  document.getElementById(`nombre-${u.id}`)?.select();
}

async function guardarNombre(u) {
  const nombre = nombreNuevo.value.trim();
  if (guardandoFicha.value) return;
  if (nombre === u.nombre) return void (cambiandoNombre.value = null);
  delete errorDe[u.id];
  guardandoFicha.value = true;
  try {
    Object.assign(u, await guardarUsuario(u.id, { nombre }));
    cambiandoNombre.value = null;
    avisar(nombre ? `Ahora todos lo ven como «${nombre}».` : `Queda solo con su usuario, «${u.username}».`);
    // Si es la propia persona, la barra lateral lo muestra ya.
    if (u.username === auth.usuario) auth.refrescarPerfil().catch(() => {});
  } catch (e) {
    errorDe[u.id] = leerError(e, "No se pudo cambiar el nombre.");
  } finally {
    guardandoFicha.value = false;
  }
}

async function cambiarRol(u, evento) {
  const id = Number(evento.target.value);
  const rol = roles.value.find((r) => r.id === id);
  delete errorDe[u.id];
  try {
    await guardarUsuario(u.id, { rol: id });
    await cargar();
    avisar(`${apodo(u)} ahora es ${rol ? nombreDeRol(rol) : "de otro rol"}.`);
  } catch (e) {
    // La lista vuelve a mostrar el rol que sigue teniendo.
    evento.target.value = u.rol_id ?? "";
    errorDe[u.id] = leerError(e, "No se pudo cambiar el rol.");
  }
}

async function alternarActivo(u) {
  delete errorDe[u.id];
  if (u.is_active) {
    const si = await preguntar({
      titulo: `¿Quitarle el acceso a ${apodo(u)}?`,
      texto: "No podrá entrar más. Sus ventas siguen a su nombre y puede devolverle el acceso cuando quiera.",
      aceptar: "Quitar acceso", cancelar: "Dejarlo como está",
    });
    if (!si) return;
  }
  u.is_active = !u.is_active;
  try {
    await guardarUsuario(u.id, { is_active: u.is_active });
    avisar(u.is_active ? `${apodo(u)} puede entrar de nuevo.` : `${apodo(u)} ya no puede entrar.`);
  } catch (e) {
    u.is_active = !u.is_active;
    errorDe[u.id] = leerError(e, "No se pudo cambiar.");
  }
}

async function abrirClave(u) {
  cambiandoNombre.value = null;
  cambiandoClave.value = u.id;
  claveNueva.value = "";
  delete errorDe[u.id];
  await nextTick();
  document.getElementById(`clave-${u.id}`)?.focus();
}

async function guardarClave(u) {
  if (guardandoFicha.value) return;
  delete errorDe[u.id];
  if (claveNueva.value.length < 6) {
    errorDe[u.id] = "La clave necesita al menos 6 caracteres.";
    return;
  }
  guardandoFicha.value = true;
  try {
    await restablecerClave(u.id, claveNueva.value);
    cambiandoClave.value = null;
    claveNueva.value = "";
    avisar(`Clave de ${apodo(u)} cambiada. Entréguesela en persona.`);
  } catch (e) {
    errorDe[u.id] = leerError(e, "No se pudo cambiar la clave.");
  } finally {
    guardandoFicha.value = false;
  }
}

onMounted(cargar);
</script>

<template>
  <div class="flex flex-col gap-8">
    <AjustesAviso :mensaje="mensaje" />

    <Esqueleto v-if="cargando" que="el personal" :piezas="4" alto="11.5rem" class="grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))]" />

    <ErrorCarga v-else-if="errorCarga" titulo="No se pudo cargar el personal" :texto="errorCarga" @reintentar="cargar" />

    <template v-else>
      <AjustesGrupo
        titulo="Quién trabaja aquí"
        ayuda="Quien se va no se borra: se le quita el acceso. Así no puede entrar más, pero sus ventas siguen a su nombre."
        sin-tarjeta
      >
        <template #accion>
          <button type="button" class="aj-boton-suave px-4" @click="irAAgregar">+ Agregar</button>
        </template>
        <div class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))] gap-3">
          <article
            v-for="u in usuarios" :key="u.id"
            class="flex min-w-0 flex-col gap-3 rounded-grupo p-4 shadow-grupo"
            :class="u.is_active ? 'bg-white' : 'bg-white/60'"
          >
            <div class="flex items-center gap-3">
              <span
                class="grid size-10 shrink-0 place-items-center rounded-full text-[15px] font-extrabold uppercase"
                :class="u.is_active ? 'bg-ajustes-suave text-panel-marca' : 'bg-ajustes-chip text-ajustes-texto-3'"
                aria-hidden="true"
              >{{ iniciales(u) }}</span>
              <div class="min-w-0 flex-1">
                <p class="line-clamp-2 text-[16px] leading-tight font-extrabold break-words">{{ apodo(u) }}</p>
                <p class="mt-0.5 truncate text-[13px] text-ajustes-texto-3">
                  <template v-if="u.nombre">{{ u.username }} · </template>
                  <span class="font-semibold" :class="u.is_active ? 'text-panel-marca' : 'text-alerta'">{{ u.is_active ? "Puede entrar" : "Sin acceso" }}</span>
                </p>
              </div>
              <button
                type="button" @click="abrirNombre(u)" :aria-label="`Cambiar el nombre de ${apodo(u)}`"
                class="aj-pulsa -mr-1.5 grid size-11 shrink-0 self-start place-items-center rounded-full text-ajustes-texto-3 hover:bg-black/5"
              >
                <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.500l4 4" /></svg>
              </button>
            </div>

            <form v-if="cambiandoNombre === u.id" class="aj-entra flex flex-col gap-2" @submit.prevent="guardarNombre(u)">
              <label :for="`nombre-${u.id}`" class="text-[14px] font-semibold text-ajustes-texto-2">Nombre de la persona</label>
              <input
                :id="`nombre-${u.id}`" v-model="nombreNuevo" type="text" maxlength="150" autocomplete="off"
                placeholder="Ana Pérez" class="aj-campo" @keydown.esc.stop="cambiandoNombre = null"
              />
              <div class="grid grid-cols-2 gap-2">
                <button type="button" class="aj-boton-claro px-3" @click="cambiandoNombre = null">Cancelar</button>
                <button type="submit" class="aj-boton px-3" :disabled="guardandoFicha">{{ guardandoFicha ? "Guardando…" : "Guardar" }}</button>
              </div>
            </form>

            <label class="text-[14px] font-semibold text-ajustes-texto-2">
              Rol
              <select
                :value="u.rol_id ?? ''" @change="cambiarRol(u, $event)"
                class="aj-campo mt-1 font-bold text-panel-tinta"
                :aria-invalid="errorDe[u.id] ? 'true' : undefined"
                :aria-describedby="errorDe[u.id] ? `error-${u.id}` : undefined"
              >
                <!-- Sin rol (superusuario, o un grupo sin su Rol): se dice,
                     en vez de una caja en blanco. -->
                <option v-if="!u.rol_id" value="" disabled>{{ u.rol_nombre || "Sin rol" }}</option>
                <option v-for="r in roles" :key="r.id" :value="r.id">{{ nombreDeRol(r) }}</option>
              </select>
            </label>

            <p v-if="errorDe[u.id]" :id="`error-${u.id}`" role="alert" class="flex items-start gap-1.5 text-[13px] leading-snug font-semibold text-alerta">
              <svg class="mt-px size-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 8v5M12 16.5h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" /></svg>
              <span>{{ errorDe[u.id] }}</span>
            </p>

            <form v-if="cambiandoClave === u.id" class="aj-entra flex flex-col gap-2" @submit.prevent="guardarClave(u)">
              <label :for="`clave-${u.id}`" class="text-[14px] font-semibold text-ajustes-texto-2">Clave nueva (6 caracteres o más)</label>
              <input
                :id="`clave-${u.id}`" v-model="claveNueva" type="text" maxlength="128" autocomplete="off"
                class="aj-campo"
              />
              <div class="grid grid-cols-2 gap-2">
                <button type="button" class="aj-boton-claro px-3" @click="cambiandoClave = null; claveNueva = ''; delete errorDe[u.id]">Cancelar</button>
                <button type="submit" class="aj-boton px-3" :disabled="guardandoFicha">{{ guardandoFicha ? "Guardando…" : "Guardar clave" }}</button>
              </div>
            </form>

            <div v-else class="mt-auto grid grid-cols-2 gap-2">
              <button type="button" class="aj-boton-suave px-3" @click="abrirClave(u)">Cambiar clave</button>
              <button type="button" class="aj-boton-claro px-3" :class="{ 'text-panel-marca': !u.is_active }" @click="alternarActivo(u)">
                {{ u.is_active ? "Quitar acceso" : "Dar acceso" }}
              </button>
            </div>
          </article>

          <p v-if="usuarios.length === 0" class="rounded-grupo bg-white p-5 text-[15px] text-ajustes-texto-2 shadow-grupo">
            Todavía no hay personal.
          </p>
        </div>
      </AjustesGrupo>

      <!-- Nuevo acceso. La clave se entrega en persona: sin correos de
           recuperación, como funciona un restaurante real. -->
      <AjustesGrupo
        titulo="Agregar una persona"
        ayuda="El nombre es lo que ve el equipo en el Salón, los turnos y los papeles. El usuario y la clave son para entrar."
      >
        <form class="@container p-4 sm:p-5" @submit.prevent="crear">
          <div class="grid gap-3 @lg:grid-cols-2">
            <label class="text-[14px] font-semibold text-ajustes-texto-2">
              Nombre <span class="font-normal">(opcional)</span>
              <input ref="campoNombre" v-model="nuevo.nombre" type="text" maxlength="150" autocomplete="off" placeholder="Carlos Restrepo" class="aj-campo mt-1 font-normal" />
            </label>
            <label class="text-[14px] font-semibold text-ajustes-texto-2">
              Usuario
              <input
                id="nuevo-usuario" v-model="nuevo.username" type="text" maxlength="150" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="carlos"
                class="aj-campo mt-1 font-normal" :aria-invalid="errorNuevo && campoMalo === 'username' ? 'true' : undefined" aria-describedby="error-nuevo" @input="errorNuevo = ''"
              />
            </label>
            <label class="text-[14px] font-semibold text-ajustes-texto-2">
              Clave
              <input
                id="nueva-clave" v-model="nuevo.password" type="text" maxlength="128" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="6 caracteres o más"
                class="aj-campo mt-1 font-normal" :aria-invalid="errorNuevo && campoMalo === 'password' ? 'true' : undefined" aria-describedby="error-nuevo" @input="errorNuevo = ''"
              />
            </label>
            <label class="text-[14px] font-semibold text-ajustes-texto-2">
              Rol
              <select v-model="nuevo.rol" class="aj-campo mt-1 font-semibold text-panel-tinta">
                <option v-for="r in roles" :key="r.id" :value="r.id">{{ nombreDeRol(r) }}</option>
              </select>
            </label>
          </div>
          <p v-if="errorNuevo" id="error-nuevo" role="alert" class="in-aviso in-aviso--mal mt-3">{{ errorNuevo }}</p>
          <button type="submit" class="aj-boton mt-4 @max-lg:w-full" :disabled="creando">{{ creando ? "Agregando…" : "Agregar persona" }}</button>
        </form>
      </AjustesGrupo>
    </template>
  </div>
</template>
