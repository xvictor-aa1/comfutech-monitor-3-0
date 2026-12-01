"""
API expuesta a pywebview (`window.pywebview.api`).

Cada método público de `ConfiguratorAPI` queda accesible desde JS
como `await window.pywebview.api.<metodo>(...)`. Los métodos con
guion bajo (`_normalize`, `_validate`, etc.) NO se exponen.
"""
import logging
import secrets
import socket
import string
from pathlib import Path

log = logging.getLogger(__name__)


class ConfiguratorAPI:
    """API JS ↔ Python para el configurador."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.system_toml = project_root / "system.toml"
        self.system_toml_example = project_root / "system.toml.example"

    # ============================================================
    # INFO
    # ============================================================
    def system_toml_exists(self) -> bool:
        return self.system_toml.exists()

    def get_paths(self) -> dict:
        """Devuelve rutas e información del proyecto."""
        return {
            "project_root": str(self.project_root),
            "system_toml": str(self.system_toml),
            "system_toml_exists": self.system_toml.exists(),
            "system_toml_example": str(self.system_toml_example),
        }

    # ============================================================
    # LOAD
    # ============================================================
    def load(self) -> dict:
        """Carga la config (defaults + existente) y la devuelve al frontend."""
        try:
            from .toml_builder import build_full_config
            data = build_full_config(self.project_root)
            return {"ok": True, "data": data}
        except Exception as e:
            log.exception("Error cargando configuración")
            return {"ok": False, "error": str(e)}

    # ============================================================
    # VALIDATE
    # ============================================================
    def validate(self, data: dict) -> dict:
        """
        Valida el payload y devuelve `{ok, errors, warnings}`.

        `errors` son bloqueantes; `warnings` son advertencias que el
        frontend muestra al usuario para que confirme antes de guardar.
        """
        try:
            data = self._normalize(data)
            errors = self._validate(data)
            warnings = self._warnings(data)
            return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}
        except Exception as e:
            return {"ok": False, "errors": [f"Error de validación: {e}"], "warnings": []}

    # ============================================================
    # SAVE
    # ============================================================
    def save(self, data: dict) -> dict:
        """Valida y guarda `system.toml` (con backup previo)."""
        try:
            from .toml_builder import save_toml
            data = self._normalize(data)
            errors = self._validate(data)
            if errors:
                return {
                    "ok": False,
                    "error": "Errores de validación: " + "; ".join(errors),
                }
            return save_toml(data, self.system_toml, backup=True)
        except Exception as e:
            log.exception("Error guardando configuración")
            return {"ok": False, "error": str(e)}

    # ============================================================
    # GENERATE SECRET KEY
    # ============================================================
    def generate_secret_key(self, length: int = 50) -> dict:
        """Genera una secret key aleatoria de `length` caracteres."""
        chars = string.ascii_letters + string.digits + "!@#$%^&*(-_=+)"
        key = "".join(secrets.choice(chars) for _ in range(length))
        return {"ok": True, "key": key}

    # ============================================================
    # TEST DB CONNECTION (TCP)
    # ============================================================
    def test_db_connection(self, host: str, port: int, timeout: float = 3.0) -> dict:
        """
        Prueba la conectividad TCP al host/puerto de la BD.

        No valida credenciales (eso requiere un driver del motor).
        Solo verifica que haya algo escuchando en host:port.
        """
        try:
            with socket.create_connection((host, int(port)), timeout=timeout):
                return {"ok": True, "message": f"Conexión TCP a {host}:{port} exitosa."}
        except socket.timeout:
            return {"ok": False, "message": f"Timeout conectando a {host}:{port}."}
        except ConnectionRefusedError:
            return {"ok": False, "message": f"Conexión rechazada en {host}:{port} (nada escuchando)."}
        except socket.gaierror as e:
            return {"ok": False, "message": f"Host no resuelto ({host}): {e}"}
        except Exception as e:
            return {"ok": False, "message": f"Error conectando: {e}"}

    # ============================================================
    # NORMALIZACIÓN
    # ============================================================
    def _normalize(self, data: dict) -> dict:
        """Normaliza tipos (bool, int, list) que vienen del frontend."""
        data = dict(data)  # shallow copy

        bool_paths = [
            ("django", "debug"),
            ("database", "postgres", "conn_health_checks"),
            ("database", "postgres", "disable_server_side_cursors"),
            ("security", "session_cookie_secure"),
            ("security", "csrf_cookie_secure"),
            ("security", "use_x_forwarded_host"),
        ]
        for path in bool_paths:
            self._set_bool(data, path)

        int_paths = [
            ("database", "mysql", "port"),
            ("database", "postgres", "port"),
            ("database", "postgres", "conn_max_age"),
            ("database", "postgres", "connect_timeout"),
            ("database", "sqlite", "timeout"),
        ]
        for path in int_paths:
            self._set_int(data, path)

        return data

    def _set_bool(self, data: dict, path: tuple) -> None:
        d = data
        for key in path[:-1]:
            if not isinstance(d.get(key), dict):
                d[key] = {}
            d = d[key]
        last = path[-1]
        val = d.get(last, False)
        if isinstance(val, str):
            d[last] = val.strip().lower() in ("true", "1", "yes", "on")
        else:
            d[last] = bool(val)

    def _set_int(self, data: dict, path: tuple) -> None:
        d = data
        for key in path[:-1]:
            if not isinstance(d.get(key), dict):
                d[key] = {}
            d = d[key]
        last = path[-1]
        try:
            d[last] = int(d.get(last, 0))
        except (ValueError, TypeError):
            d[last] = 0

    # ============================================================
    # VALIDACIÓN (bloqueante)
    # ============================================================
    def _validate(self, data: dict) -> list:
        errors: list = []
        django = data.get("django", {})
        database = data.get("database", {})
        security = data.get("security", {})

        # Django
        sk = (django.get("secret_key") or "").strip()
        if not sk:
            errors.append("Secret Key es obligatoria.")
        elif len(sk) < 30:
            errors.append("Secret Key debe tener al menos 30 caracteres.")
        elif sk == "cambia-esto-por-una-clave-larga-aleatoria-de-al-menos-50-caracteres":
            errors.append("Secret Key es el placeholder del ejemplo. Usa 'Generar'.")

        if not (django.get("allowed_hosts") or "").strip():
            errors.append("Allowed hosts no puede estar vacío.")

        # Database
        engine = (database.get("engine") or "").strip().lower()
        if engine not in ("mysql", "postgres", "postgresql", "psql", "sqlite"):
            errors.append(f"Motor de BD inválido: '{engine}'.")
        elif engine == "mysql":
            errors += self._validate_db_section(database.get("mysql", {}), "MySQL")
        elif engine in ("postgres", "postgresql", "psql"):
            errors += self._validate_db_section(database.get("postgres", {}), "PostgreSQL")
        elif engine == "sqlite":
            sq = database.get("sqlite", {})
            if not (sq.get("name") or "").strip():
                errors.append("Base de datos (SQLite): nombre de archivo es obligatorio.")

        # Security
        samesite = (security.get("session_cookie_samesite") or "").strip()
        if samesite not in ("Lax", "Strict", "None"):
            errors.append("SameSite debe ser Lax, Strict o None.")
        if samesite == "None" and not security.get("session_cookie_secure"):
            errors.append("SameSite=None requiere 'Cookies seguras (HTTPS)' activado.")

        origins = security.get("csrf_trusted_origins") or []
        if isinstance(origins, str):
            origins = [o.strip() for o in origins.split("\n") if o.strip()]
        for origin in origins:
            if not (origin.startswith("http://") or origin.startswith("https://")):
                errors.append(
                    f"CSRF origin inválido: '{origin}' (debe empezar por http:// o https://)."
                )
        return errors

    def _validate_db_section(self, section: dict, label: str) -> list:
        errors: list = []
        if not (section.get("name") or "").strip():
            errors.append(f"Base de datos ({label}): nombre es obligatorio.")
        if not (section.get("user") or "").strip():
            errors.append(f"Base de datos ({label}): usuario es obligatorio.")
        if not (section.get("host") or "").strip():
            errors.append(f"Base de datos ({label}): host es obligatorio.")
        port = section.get("port", 0)
        if not isinstance(port, int) or not (1 <= port <= 65535):
            errors.append(f"Base de datos ({label}): puerto debe ser 1-65535.")
        return errors

    # ============================================================
    # WARNINGS (no bloqueantes)
    # ============================================================
    def _warnings(self, data: dict) -> list:
        warnings: list = []
        django = data.get("django", {})
        database = data.get("database", {})
        security = data.get("security", {})

        if django.get("debug"):
            warnings.append("DEBUG está activado. NUNCA usar en producción.")

        if "*" in (django.get("allowed_hosts") or ""):
            warnings.append("ALLOWED_HOSTS contiene '*'. Solo usar en desarrollo.")

        sk = django.get("secret_key") or ""
        if 30 <= len(sk) < 50:
            warnings.append("Secret Key tiene <50 caracteres. Se recomienda >=50.")

        if security.get("session_cookie_secure") or security.get("csrf_cookie_secure"):
            warnings.append(
                "Cookies seguras activadas. Asegúrate de servir el sitio por "
                "HTTPS, o los usuarios no podrán iniciar sesión."
            )

        if database.get("engine") in ("postgres", "postgresql", "psql"):
            pg = database.get("postgres", {})
            port = pg.get("port")
            host = (pg.get("host") or "").lower()
            is_pooler = (port == 6543) or ("pooler.supabase.com" in host)
            if is_pooler:
                if pg.get("conn_max_age") != 0:
                    warnings.append(
                        "Supabase Transaction Pooler (:6543) requiere conn_max_age=0."
                    )
                if not pg.get("disable_server_side_cursors"):
                    warnings.append(
                        "Supabase Transaction Pooler (:6543) requiere "
                        "disable_server_side_cursors=true."
                    )

        return warnings