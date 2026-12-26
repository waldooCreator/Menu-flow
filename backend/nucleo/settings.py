"""
Configuración de Django. Todo lo que cambia entre instancias (una por
restaurante, SPEC-009) viene de variables de entorno, nunca escrito aquí.
"""

from pathlib import Path
import os
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Carga el .env de la raíz del proyecto (un nivel arriba de backend/)
load_dotenv(BASE_DIR.parent / ".env")


def _bool_env(nombre, por_defecto="False"):
    return os.environ.get(nombre, por_defecto).strip().lower() in ("1", "true", "sí", "si")


def _entero_env(nombre, por_defecto):
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        return por_defecto
    try:
        return int(valor)
    except ValueError:
        raise ImproperlyConfigured(f"{nombre} debe ser un número entero, y vale «{valor}».") from None


def _ruta_env(nombre, por_defecto):
    """Absoluta tal cual; relativa, desde backend/ (`BASE_DIR / "/abs"` da "/abs")."""
    return BASE_DIR / (os.environ.get(nombre, "").strip() or por_defecto)


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "clave-insegura-solo-para-desarrollo")
DEBUG = _bool_env("DJANGO_DEBUG", "True")
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

# En desarrollo se acepta cualquier host: el PC se abre desde el celular por
# la IP de la red local, que cambia cada vez que se cambia de red o de
# hotspot. Fijarla a mano seria una molestia constante.
# En produccion NUNCA se llega aqui, porque DEBUG es False.
if DEBUG:
    ALLOWED_HOSTS = ["*"]

# SPEC-026: detrás de tailscale serve o de nginx, Django recibe HTTP y armaría
# las URLs de /media con http://, que la AR del celular no acepta. Solo se
# activa donde el proxy fija la cabecera.
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https") if _bool_env("DJANGO_PROXY_HTTPS") else None
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Lookups de PostgreSQL: `unaccent` para buscar en el libro sin tildes (SPEC-024).
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
    "corsheaders",
    # El paquete del proyecto también es app desde SPEC-027: aquí vive el
    # modelo `Rol`, junto a `permisos.py` y la gestión de usuarios, que ya
    # estaban en `nucleo` porque los usan todas las apps por igual.
    "nucleo",
    "configuracion",
    "menu",
    "estaciones",
    "pedidos",
    "ventas",
    "clientes",
    "impresion",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "nucleo.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "nucleo.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "terra"),
        "USER": os.environ.get("DB_USER", "terra"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5433"),
        # Dos corridas de pruebas a la vez (agentes en paralelo) necesitan
        # bases de prueba distintas: DB_TEST_NAME=test_terra_b
        "TEST": {"NAME": os.environ.get("DB_TEST_NAME") or None},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Español, tal como manda la regla de idioma del proyecto (CLAUDE.md)
LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Rutas relativas configurables (SPEC-009 / ADR de despliegue multi-instancia):
# cada instancia en el VPS define su propia carpeta de medios.
MEDIA_URL = os.environ.get("MEDIA_URL", "/media/")
MEDIA_ROOT = BASE_DIR / os.environ.get("MEDIA_ROOT", "media")

# --- Modelos 3D (SPEC-026, ADR-011) -----------------------------------------
# Límites técnicos y rutas del procesador. Van en el .env de cada instancia y no en el
# panel: deben coincidir con el servidor web (client_max_body_size de nginx), y el
# administrador no debe poder pasarse de lo que aguanta el servidor. Las rutas pueden ser
# absolutas o relativas a backend/ (como MEDIA_ROOT).
MODELO_3D_NODE = os.environ.get("MODELO_3D_NODE", "").strip() or "node"
MODELO_3D_SCRIPT = _ruta_env("MODELO_3D_SCRIPT", "herramientas/modelos3d/procesar-modelo.mjs")
MODELO_3D_PESO_MAXIMO_MB = _entero_env("MODELO_3D_PESO_MAXIMO_MB", 100)
MODELO_3D_USDZ_PESO_MAXIMO_MB = _entero_env("MODELO_3D_USDZ_PESO_MAXIMO_MB", 30)
MODELO_3D_TRIANGULOS = _entero_env("MODELO_3D_TRIANGULOS", 50_000)
MODELO_3D_TEXTURA_PX = _entero_env("MODELO_3D_TEXTURA_PX", 2048)
MODELO_3D_PESO_OBJETIVO_MB = _entero_env("MODELO_3D_PESO_OBJETIVO_MB", 5)
MODELO_3D_PESO_SALIDA_MAXIMO_MB = _entero_env("MODELO_3D_PESO_SALIDA_MAXIMO_MB", 10)
MODELO_3D_TIEMPO_MAXIMO_S = _entero_env("MODELO_3D_TIEMPO_MAXIMO_S", 300)
MODELO_3D_MEMORIA_MB = _entero_env("MODELO_3D_MEMORIA_MB", 2048)
MODELO_3D_INTERVALO_S = _entero_env("MODELO_3D_INTERVALO_S", 5)
MODELO_3D_GRACIA_S = _entero_env("MODELO_3D_GRACIA_S", 600)
# Lo subido espera aquí, FUERA de MEDIA_ROOT: nada crudo se sirve nunca (SPEC-026, regla 5).
MODELO_3D_PENDIENTES_ROOT = _ruta_env("MODELO_3D_PENDIENTES_ROOT", "privado/modelos-pendientes")
MODELO_3D_LATIDO = _ruta_env("MODELO_3D_LATIDO", "privado/latido-procesador")
# En un VPS con varias instancias se apunta a un candado común, para procesar de a uno.
MODELO_3D_CANDADO = _ruta_env("MODELO_3D_CANDADO", "privado/procesar_modelos_3d.lock")

# Una subida de más de 2,5 MB pasa por un temporal. Vacío = el del sistema; en producción, una
# carpeta en disco (en este Fedora /tmp es memoria, tmpfs).
FILE_UPLOAD_TEMP_DIR = os.environ.get("FILE_UPLOAD_TEMP_DIR", "").strip() or None

# --- Impresoras (SPEC-028) ----------------------------------------------------
# De dónde se descarga el programa que imprime en el local: la carpeta del
# repositorio. Relativa a backend/ o absoluta, como las de los modelos 3D.
PUENTE_IMPRESION_DIR = _ruta_env("PUENTE_IMPRESION_DIR", "../puente-impresion")

# --- Avisos Web Push (SPEC-027) ---------------------------------------------
# Llaves VAPID de este servidor: se generan una vez con
# `python manage.py generar_llaves_push` y van en el .env de cada instancia
# (cada restaurante, las suyas). Vacías = sin avisos al teléfono, sin errores.
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
# A quién contacta el servicio de push si este servidor abusa: mailto: o https:.
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "").strip() or "mailto:admin@terra.local"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- API (DRF) ------------------------------------------------------------
# Django es solo API y permisos (decisión del autor, ADR-006): ninguna vista
# renderiza HTML. Todo el frontend —cliente, mesero/estación y admin— es Vue
# y consume esta API.

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    # Por defecto cerrado (solo autenticados). Cada vista pública (menú,
    # configuración) declara explícitamente AllowAny — nunca al revés, para
    # que un endpoint nuevo no quede abierto por olvido.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 100,
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
}

# --- CORS -------------------------------------------------------------
# Orígenes de Vue permitidos. En el VPS, cada instancia define el suyo
# (mismo patrón que puerto/DB/medios por instancia — ADR-006).
CORS_ALLOWED_ORIGINS = [
    o.strip() for o in os.environ.get(
        "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",") if o.strip()
]
