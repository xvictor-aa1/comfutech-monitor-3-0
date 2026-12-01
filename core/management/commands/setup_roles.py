# core/management/commands/setup_roles.py
"""
Comando para crear los grupos de roles del sistema.

**Alternativa manual** a la creación automática de roles que ocurre en
`core/views_auth.py::superadmin_setup` al cargar la página de setup
inicial. El comando sigue siendo útil para:

  · Provisionar la BD sin pasar por la UI (scripts de instalación).
  · Reinstalar / reparar los grupos si se borraron por error.
  · CI/CD que verifica el estado del sistema.

Internamente delega en `core.roles.ensure_roles_exist()`, así que la
lógica es idéntica a la que corre desde la vista de setup.
"""
from django.core.management.base import BaseCommand

from core.roles import GROUP_ADMIN, GROUP_USER, ensure_roles_exist


class Command(BaseCommand):
    help = "Crea los grupos de roles del sistema Comfutech"

    def handle(self, *args, **options):
        """
        Crea (o verifica) los grupos 'Administrador' y 'Usuario'.

        El rol 'superadmin' se maneja con `is_superuser=True` en el
        modelo `User` (no usa grupo). Este comando es idempotente:
        puede ejecutarse varias veces sin efectos secundarios.
        """
        result = ensure_roles_exist()

        for name in result["created"]:
            self.stdout.write(
                self.style.SUCCESS(f"[+] Grupo '{name}' creado")
            )
        for name in result["existing"]:
            self.stdout.write(
                self.style.WARNING(f"[=] Grupo '{name}' ya existía")
            )

        # Si ambos fallaron (BD no disponible, etc.), avisar.
        if not result["created"] and not result["existing"]:
            self.stdout.write(self.style.ERROR(
                "[!] No se pudieron crear ni verificar los grupos. "
                "Revisa la conexión a la BD."
            ))
            return

        self.stdout.write(self.style.SUCCESS(
            "\nRoles configurados. Los superusuarios (is_superuser=True) "
            "tienen el rol 'superadmin' automáticamente."
        ))