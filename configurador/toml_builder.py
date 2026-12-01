"""
Lógica de lectura/escritura de `system.toml`.

No depende de Django: es standalone. Solo `tomlkit` (para preservar
comentarios al escribir) y `tomllib` (stdlib, para leer).
"""
import shutil
from pathlib import Path

import tomlkit


# ============================================================
# DEFAULTS (basados en system.toml.example)
# ============================================================
DEFAULTS: dict = {
    "django": {
        "secret_key": "",
        "debug": False,
        "allowed_hosts": "localhost,127.0.0.1",
        "log_level": "INFO",
    },
    "database": {
        "engine": "mysql",
        "mysql": {
            "name": "monitoreo_red",
            "user": "monitor",
            "password": "",
            "host": "localhost",
            "port": 3306,
            "charset": "utf8mb4",
        },
        "postgres": {
            "name": "monitoreo_red",
            "user": "monitor",
            "password": "",
            "host": "localhost",
            "port": 5432,
            "conn_max_age": 0,
            "conn_health_checks": True,
            "disable_server_side_cursors": True,
            "sslmode": "require",
            "connect_timeout": 10,
        },
        "sqlite": {
            "name": "db.sqlite3",
            "timeout": 20,
        },
    },
    "security": {
        "session_cookie_secure": False,
        "csrf_cookie_secure": False,
        "session_cookie_samesite": "Lax",
        "use_x_forwarded_host": False,
        "secure_proxy_ssl_header_name": "HTTP_X_FORWARDED_PROTO",
        "secure_proxy_ssl_header_value": "https",
        "csrf_trusted_origins": [],
    },
    "email_backend": {
        "backend": "django.core.mail.backends.smtp.EmailBackend",
    },
}


# ============================================================
# LECTURA
# ============================================================
def _deep_merge(base: dict, override: dict) -> dict:
    """
    Merge recursivo. Los valores de `override` sobrescriben a `base`.

    Las claves presentes solo en `override` también se incluyen.
    No muta ninguno de los dos argumentos.
    """
    result: dict = {}
    for key, value in base.items():
        if key in override and isinstance(value, dict) and isinstance(override[key], dict):
            result[key] = _deep_merge(value, override[key])
        else:
            result[key] = override.get(key, value)
    for key in override:
        if key not in result:
            result[key] = override[key]
    return result


def load_toml(path: Path) -> dict:
    """Carga un archivo TOML como dict. Vacío si no existe o falla."""
    if not path.exists():
        return {}
    try:
        import tomllib
        with path.open("rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def build_full_config(project_root: Path) -> dict:
    """
    Devuelve la config completa (defaults + sistema existente).

    Si existe `system.toml`, sus valores sobrescriben los defaults.
    Las claves faltantes se rellenan con los defaults.
    """
    system_toml = project_root / "system.toml"
    existing = load_toml(system_toml)
    return _deep_merge(DEFAULTS, existing)


# ============================================================
# ESCRITURA
# ============================================================
def save_toml(config: dict, path: Path, backup: bool = True) -> dict:
    """
    Guarda la configuración en `system.toml`.

    - Si el archivo ya existe: se hace backup a `system.toml.bak` y se
      actualiza preservando comentarios con tomlkit.
    - Si no existe: se genera desde cero con comentarios explicativos.

    Returns:
        dict con `{ok, backup_path?, message?, error?}`.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        backup_path: Path | None = None
        if backup and path.exists():
            backup_path = path.with_suffix(".toml.bak")
            try:
                shutil.copy2(path, backup_path)
            except Exception as e:
                return {"ok": False, "error": f"No se pudo crear backup: {e}"}

        if path.exists():
            doc = _update_existing_doc(path, config)
        else:
            doc = _build_new_doc(config)

        with path.open("w", encoding="utf-8") as f:
            f.write(tomlkit.dumps(doc))

        # Permisos restrictivos en Unix
        try:
            import os
            if os.name == "posix":
                os.chmod(path, 0o600)
        except Exception:
            pass

        return {
            "ok": True,
            "backup_path": str(backup_path) if backup_path else None,
            "message": f"Configuración guardada en {path.name}",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _update_existing_doc(path: Path, config: dict) -> "tomlkit.TOMLDocument":
    """
    Actualiza un TOML existente preservando comentarios y orden.

    Recorre `config` recursivamente y asigna cada valor en el documento.
    tomlkit actualiza in-place, respetando los comentarios y espacios.
    """
    with path.open("r", encoding="utf-8") as f:
        doc = tomlkit.parse(f.read())

    for section, values in config.items():
        if not isinstance(values, dict):
            continue
        if section not in doc:
            doc[section] = tomlkit.table()
        section_table = doc[section]
        for key, value in values.items():
            if isinstance(value, dict):
                if key not in section_table:
                    section_table[key] = tomlkit.table()
                sub_table = section_table[key]
                for sub_key, sub_value in value.items():
                    sub_table[sub_key] = sub_value
            else:
                section_table[key] = value
    return doc


def _build_new_doc(config: dict) -> "tomlkit.TOMLDocument":
    """
    Genera un TOML nuevo con comentarios explicativos.

    Se usa cuando `system.toml` no existe todavía (primera ejecución
    del configurador). El resultado es similar a `system.toml.example`
    pero relleno con los valores actuales del formulario.
    """
    doc = tomlkit.document()

    # Header
    doc.add(tomlkit.comment("=" * 60))
    doc.add(tomlkit.comment("system.toml — Configuración de arranque de Django"))
    doc.add(tomlkit.comment("=" * 60))
    doc.add(tomlkit.comment("Este archivo contiene credenciales. NO lo versiones."))
    doc.add(tomlkit.comment("Se lee UNA SOLA VEZ al arrancar Django."))
    doc.add(tomlkit.comment("Cualquier cambio aquí requiere reiniciar el servicio."))
    doc.add(tomlkit.comment("=" * 60))
    doc.add(tomlkit.nl())

    # [django]
    doc.add(tomlkit.comment("DJANGO"))
    doc.add(tomlkit.nl())
    django = tomlkit.table()
    django.add(tomlkit.comment("Clave secreta de Django (firma sesiones, CSRF, etc.). NUNCA la compartas."))
    django["secret_key"] = config["django"]["secret_key"]
    django.add(tomlkit.nl())
    django.add(tomlkit.comment("Modo debug. NUNCA activar en producción (expone trazas)."))
    django["debug"] = config["django"]["debug"]
    django.add(tomlkit.nl())
    django.add(tomlkit.comment("Hosts/IPs permitidos por Django, separados por coma."))
    django["allowed_hosts"] = config["django"]["allowed_hosts"]
    django.add(tomlkit.nl())
    django.add(tomlkit.comment("Nivel de log: DEBUG | INFO | WARNING | ERROR | CRITICAL"))
    django["log_level"] = config["django"]["log_level"]
    doc["django"] = django
    doc.add(tomlkit.nl())

    # [database]
    doc.add(tomlkit.comment("BASE DE DATOS — SELECTOR DE MOTOR"))
    doc.add(tomlkit.comment("engine = mysql | postgres | postgresql | psql | sqlite"))
    doc.add(tomlkit.nl())
    database = tomlkit.table()
    database["engine"] = config["database"]["engine"]
    doc["database"] = database
    doc.add(tomlkit.nl())

    # [database.mysql]
    doc.add(tomlkit.comment("MySQL (aplica si engine = 'mysql')"))
    mysql = tomlkit.table()
    for key, value in config["database"]["mysql"].items():
        mysql[key] = value
    doc["database"]["mysql"] = mysql
    doc.add(tomlkit.nl())

    # [database.postgres]
    doc.add(tomlkit.comment("PostgreSQL / Supabase (aplica si engine = 'postgres')"))
    postgres = tomlkit.table()
    for key, value in config["database"]["postgres"].items():
        postgres[key] = value
    doc["database"]["postgres"] = postgres
    doc.add(tomlkit.nl())

    # [database.sqlite]
    doc.add(tomlkit.comment("SQLite (aplica si engine = 'sqlite')"))
    sqlite = tomlkit.table()
    for key, value in config["database"]["sqlite"].items():
        sqlite[key] = value
    doc["database"]["sqlite"] = sqlite
    doc.add(tomlkit.nl())

    # [security]
    doc.add(tomlkit.comment("SEGURIDAD DE COOKIES Y PROXY"))
    doc.add(tomlkit.comment("Activa los flags de cookies solo si el sitio se sirve por HTTPS."))
    doc.add(tomlkit.nl())
    security = tomlkit.table()
    for key, value in config["security"].items():
        security[key] = value
    doc["security"] = security
    doc.add(tomlkit.nl())

    # [email_backend]
    doc.add(tomlkit.comment("EMAIL BACKEND (bootstrap de Django)"))
    doc.add(tomlkit.comment("Los datos SMTP concretos viven en config.toml [email]."))
    doc.add(tomlkit.nl())
    email = tomlkit.table()
    email["backend"] = config["email_backend"]["backend"]
    doc["email_backend"] = email

    return doc