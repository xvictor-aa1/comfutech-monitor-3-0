"""
Gestión del `config.toml` **propio del launcher**.

Este archivo NO tiene nada que ver con el `config.toml` del proyecto
Django. Aquí solo se persiste la URL/IP del servidor Django al que el
launcher se conecta. Vive en `App/config.toml` para que el launcher
sea completamente autocontenido y portable.

Formato:
    [server]
    url = "http://localhost:8000"
"""
import logging
import tomllib
from pathlib import Path

log = logging.getLogger(__name__)

CONFIG_PATH: Path = Path(__file__).resolve().parent / "config.toml"
DEFAULT_URL = "http://localhost:8000"


def load_url() -> str:
    """Lee la URL guardada. Devuelve el default si no existe o falla."""
    if not CONFIG_PATH.exists():
        return DEFAULT_URL
    try:
        with CONFIG_PATH.open("rb") as f:
            data = tomllib.load(f)
        url = (data.get("server", {}).get("url") or "").strip()
        return url or DEFAULT_URL
    except Exception as e:
        log.warning("No se pudo leer %s: %s", CONFIG_PATH, e)
        return DEFAULT_URL


def save_url(url: str) -> None:
    """
    Persiste la URL en `config.toml`.

    Formato simple y controlado (sin comentarios): el launcher no
    necesita preservar contenido porque solo escribe un único valor.
    """
    if not url:
        raise ValueError("URL vacía")
    content = f'[server]\nurl = "{url}"\n'
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(content, encoding="utf-8")
    try:
        import os
        if os.name == "posix":
            os.chmod(CONFIG_PATH, 0o600)
    except Exception:
        pass