from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalogo import ETIQUETAS_DE_FABRICA, ORDEN_ROLES
from .permisos import permisos_de, tiene_permiso


class PerfilView(APIView):
    """
    GET /api/auth/perfil/ — quién soy, qué rol tengo y qué puedo hacer. Lo
    usa Vue justo después del login para llevar a cada usuario a SU pantalla
    y ocultarle las que no le corresponden.

    `permisos` (SPEC-027) es lo que manda: las rutas del frontend piden un
    código. `rol`, `roles` y `puede_cobrar` se conservan para lo que todavía
    los lee.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        if u.is_superuser:
            rol = "admin"
            roles = ["admin"]
        else:
            roles = sorted(
                u.groups.values_list("name", flat=True),
                key=lambda nombre: (ORDEN_ROLES.get(nombre, 99), nombre),
            )
            rol = roles[0] if roles else "sin-rol"
        return Response({
            # Para reconocer lo propio (su mesa, su llamado): el nombre no
            # sirve, porque se muestra el completo y no el de usuario.
            "id": u.id,
            "usuario": u.username,
            "nombre": u.get_full_name().strip() or u.username,
            "rol": rol,
            "rol_nombre": ETIQUETAS_DE_FABRICA.get(rol, rol if roles else "Sin rol"),
            "roles": roles,
            "permisos": permisos_de(u),
            "puede_cobrar": tiene_permiso(u, "caja.cobrar"),
        })
