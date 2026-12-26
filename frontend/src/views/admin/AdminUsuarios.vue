<script setup>
/**
 * Personal del restaurante (SPEC-007): meseros y cocina. Hasta hoy,
 * contratar a alguien exigía la terminal del servidor.
 *
 * Deliberadamente simple: usuario, clave, rol, activo. La clave la fija y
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
import { computed, onMounted, reactive, ref } from "vue";
import {
  listarUsuarios, guardarUsuario, restablecerClave, listarRoles,
} from "../../api/administracion";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import AjustesAviso from "../../components/ajustes/AjustesAviso.vue";

const usuarios = ref([]);
const roles = ref([]);
const cargando = ref(true);
const mensaje = ref(null);
// El error de cada tarjeta, a la vista junto a la persona (p. ej. «nadie más
// podría administrar al personal»): un aviso que se va solo no alcanza.
const errorDe = reactive({});

/** Para una persona nueva se sugiere «Mesero», el rol más común. */
const rolSugerido = computed(() => (roles.value.find((r) => r.nombre === "mesero") ?? roles.value[0])?.id ?? "");
const nuevo = ref({ username: "", password: "", rol: "" });
const cambiandoClave = ref(null); // id
const claveNueva = ref("");

/** «Mesero» para un rol de fábrica, su propio nombre para uno a la medida. */
const nombreDeRol = (r) => (r.es_sistema ? r.etiqueta : r.nombre) || r.nombre;

function avisar(texto, error = false) {
  mensaje.value = { texto, error };
  setTimeout(() => (mensaje.value = null), 3500);
}

function primerError(e, porDefecto) {
  const datos = e?.response?.data;
  if (datos && typeof datos === "object") {
    const v = datos.detalle ?? datos.rol ?? datos.username ?? datos.password ?? Object.values(datos)[0];
    if (v) return Array.isArray(v) ? String(v[0]) : String(v);
  }
  return porDefecto;
}

async function cargar() {
  const [lista, deRoles] = await Promise.all([listarUsuarios(), listarRoles()]);
  usuarios.value = lista;
  roles.value = deRoles;
  if (!nuevo.value.rol) nuevo.value.rol = rolSugerido.value;
  cargando.value = false;
}

async function crear() {
  const { username, password, rol } = nuevo.value;
  if (!username.trim() || password.length < 6) {
    avisar("Escriba un usuario y una clave de al menos 6 caracteres.", true);
    return;
  }
  try {
    await guardarUsuario(null, { username: username.trim(), password, rol });
    nuevo.value = { username: "", password: "", rol: rolSugerido.value };
    await cargar();
    avisar("Persona agregada. Entréguele su clave en persona.");
  } catch (e) {
    avisar(primerError(e, "No se pudo crear."), true);
  }
}

async function cambiarRol(u, evento) {
  const id = Number(evento.target.value);
  const rol = roles.value.find((r) => r.id === id);
  delete errorDe[u.id];
  try {
    await guardarUsuario(u.id, { rol: id });
    await cargar();
    avisar(`${u.username} ahora es ${rol ? nombreDeRol(rol) : "de otro rol"}`);
  } catch (e) {
    // La lista vuelve a mostrar el rol que sigue teniendo.
    evento.target.value = u.rol_id ?? "";
    errorDe[u.id] = primerError(e, "No se pudo cambiar el rol.");
  }
}

async function alternarActivo(u) {
  delete errorDe[u.id];
  u.is_active = !u.is_active;
  try {
    await guardarUsuario(u.id, { is_active: u.is_active });
    avisar(u.is_active ? `${u.username} puede entrar de nuevo` : `${u.username} ya no puede entrar — su historial queda`);
  } catch (e) {
    u.is_active = !u.is_active;
    errorDe[u.id] = primerError(e, "No se pudo cambiar.");
  }
}

async function guardarClave(u) {
  try {
    await restablecerClave(u.id, claveNueva.value);
    cambiandoClave.value = null;
    claveNueva.value = "";
    avisar(`Clave de ${u.username} actualizada`);
  } catch (e) {
    avisar(e.response?.data?.detalle || "No se pudo cambiar la clave.", true);
  }
}

onMounted(cargar);
</script>

<template>
  <div class="flex flex-col gap-8">
    <AjustesAviso :mensaje="mensaje" />

    <div v-if="cargando" class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15rem),1fr))] gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 3" :key="n" class="h-44 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <template v-else>
      <AjustesGrupo
        titulo="Quién trabaja aquí"
        ayuda="Quien se va no se borra: se le quita el acceso. Así no puede entrar más, pero sus ventas siguen a su nombre."
        sin-tarjeta
      >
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
              >{{ u.username.slice(0, 2) }}</span>
              <div class="min-w-0 flex-1">
                <p class="truncate text-[16px] font-extrabold">{{ u.username }}</p>
                <p class="text-[13px] font-semibold" :class="u.is_active ? 'text-panel-marca' : 'text-alerta'">
                  {{ u.is_active ? "Puede entrar" : "Sin acceso" }}
                </p>
              </div>
            </div>

            <label class="text-[12px] font-bold text-ajustes-texto-3">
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
              <label :for="`clave-${u.id}`" class="text-[12px] font-bold text-ajustes-texto-3">Clave nueva (mínimo 6)</label>
              <input
                :id="`clave-${u.id}`" v-model="claveNueva" type="text" maxlength="128" autocomplete="off"
                class="aj-campo"
              />
              <div class="flex gap-2">
                <button type="button" class="aj-boton-claro flex-1 px-3" @click="cambiandoClave = null; claveNueva = ''">Cancelar</button>
                <button type="submit" class="aj-boton flex-1 px-3">Cambiar</button>
              </div>
            </form>

            <div v-else class="mt-auto grid grid-cols-2 gap-2">
              <button type="button" class="aj-boton-suave px-3" @click="cambiandoClave = u.id; claveNueva = ''">Cambiar clave</button>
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
        ayuda="Escriba un usuario corto y una clave de al menos 6 caracteres, y entréguesela en persona."
      >
        <form class="@container p-4 sm:p-5" @submit.prevent="crear">
          <div class="grid gap-3 @xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_10rem_auto] @xl:items-end">
            <label class="text-[13px] font-bold text-ajustes-texto-3">
              Usuario
              <input v-model="nuevo.username" type="text" maxlength="150" autocomplete="off" placeholder="p. ej. carlos" class="aj-campo mt-1" />
            </label>
            <label class="text-[13px] font-bold text-ajustes-texto-3">
              Clave
              <input v-model="nuevo.password" type="text" maxlength="128" autocomplete="off" placeholder="mínimo 6" class="aj-campo mt-1" />
            </label>
            <label class="text-[13px] font-bold text-ajustes-texto-3">
              Rol
              <select v-model="nuevo.rol" class="aj-campo mt-1 font-semibold text-panel-tinta">
                <option v-for="r in roles" :key="r.id" :value="r.id">{{ nombreDeRol(r) }}</option>
              </select>
            </label>
            <button type="submit" class="aj-boton">+ Agregar persona</button>
          </div>
        </form>
      </AjustesGrupo>
    </template>
  </div>
</template>
