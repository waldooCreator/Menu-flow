from django.contrib.auth.models import Group
from django.db import models


class Rol(models.Model):
    """
    Lo que puede hacer un rol (SPEC-027). El rol en sí sigue siendo un
    `Group` de Django —los usuarios ya estaban en grupos y así no se mueve
    nada—; esto le cuelga la descripción y la lista de permisos.

    `permisos` es una lista de códigos de `nucleo.catalogo`: una lista JSON y
    no una tabla porque el catálogo es fijo en código y pequeño, y el rol se
    edita completo de una vez desde una sola pantalla.

    `es_sistema`: los cuatro de fábrica (admin, cajero, mesero, cocina). Se
    pueden editar pero no borrar ni renombrar: el sistema los reconoce por
    su nombre (pantalla de inicio, a quién se le abre turno…).
    """

    grupo = models.OneToOneField(Group, on_delete=models.CASCADE, related_name="rol")
    descripcion = models.CharField(max_length=200, blank=True)
    permisos = models.JSONField(default=list, blank=True)
    es_sistema = models.BooleanField(default=False)

    class Meta:
        verbose_name = "rol"
        verbose_name_plural = "roles"
        ordering = ["-es_sistema", "grupo__name"]

    @property
    def nombre(self):
        return self.grupo.name

    def __str__(self):
        return self.grupo.name
