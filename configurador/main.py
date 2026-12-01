#!/usr/bin/env python3
"""
Configurador de system.toml — Comfutech Monitor.

Aplicación standalone con pywebview para configurar el archivo
`system.toml` (bootstrap de Django) desde una interfaz gráfica
idéntica al design system de Comfutech Monitor.

Uso:
    python configurador/main.py
    python configurador/main.py --root /ruta/al/proyecto
    python -m configurador.main

Requisitos:
    pip install pywebview tomlkit

La primera ejecución requiere conexión a internet para cargar
Bootstrap desde CDN. El resto de la app es 100% offline.
"""
import argparse
import sys
from pathlib import Path

# ============================================================
# FIX: Asegurar que el root del proyecto esté en sys.path
# ============================================================
# Cuando se ejecuta `python configurador/main.py`, Python añade
# `configurador/` a sys.path, pero NO el directorio del proyecto
# (`C:\comfutech-monitor`). Por eso `from configurador.api import X`
# fallaría con `ModuleNotFoundError: No module named 'configurador'`.
#
# Este bloque añade el directorio padre de `configurador/` (es decir,
# el root del proyecto) a sys.path ANTES de cualquier import del
# paquete `configurador`. Funciona tanto con `python configurador/main.py`
# como con `python -m configurador.main`.
_SCRIPT_DIR = Path(__file__).resolve().parent        # .../configurador/
_PROJECT_PARENT = _SCRIPT_DIR.parent                 # .../proyecto/
if str(_PROJECT_PARENT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_PARENT))


try:
    import webview
except ImportError:
    print("ERROR: pywebview no está instalado.")
    print("Instala con: pip install pywebview tomlkit")
    sys.exit(1)

try:
    import tomlkit  # noqa: F401
except ImportError:
    print("ERROR: tomlkit no está instalado.")
    print("Instala con: pip install pywebview tomlkit")
    sys.exit(1)


def _find_project_root(start: Path) -> Path:
    """
    Busca el directorio del proyecto (que contenga manage.py y
    system.toml.example) subiendo directorios desde `start`.

    Fallback: devuelve el directorio del script.
    """
    current = start.resolve()
    for _ in range(10):
        if (current / "manage.py").exists() and (current / "system.toml.example").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent
    return start.resolve()


def _build_inline_html(web_dir: Path) -> str:
    """
    Lee `index.html` y embebe `style.css` y `app.js` inline.

    Esto permite pasar `html=` a pywebview sin servir archivos
    desde disco, evitando problemas de CORS/file:// con los
    `<link>` y `<script src=>` relativos.

    Los archivos permanecen separados en disco (editables), y se
    inyectan al arrancar la app.
    """
    index_path = web_dir / "index.html"
    css_path = web_dir / "style.css"
    js_path = web_dir / "app.js"

    if not index_path.exists():
        raise FileNotFoundError(f"Falta {index_path}")

    html = index_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    js = js_path.read_text(encoding="utf-8") if js_path.exists() else ""

    html = html.replace("/* __INLINE_CSS__ */", css)
    html = html.replace("// __INLINE_JS__", js)
    return html


def main():
    parser = argparse.ArgumentParser(
        description="Configurador de system.toml para Comfutech Monitor",
    )
    parser.add_argument(
        "--root", type=Path, default=None,
        help="Ruta al directorio del proyecto (donde está manage.py). "
             "Si se omite, se autodetecta.",
    )
    args = parser.parse_args()

    project_root = args.root.resolve() if args.root else _find_project_root(
        Path(__file__).resolve().parent
    )

    if not (project_root / "manage.py").exists():
        print(f"ERROR: no se encontró manage.py en {project_root}")
        print("Usa --root para especificar la ruta correcta.")
        sys.exit(1)

    if not (project_root / "system.toml.example").exists():
        print(f"ERROR: no se encontró system.toml.example en {project_root}")
        sys.exit(1)

    # Import diferido (ahora sí funciona gracias al sys.path fix de arriba)
    from configurador.api import ConfiguratorAPI

    api = ConfiguratorAPI(project_root)

    web_dir = Path(__file__).parent / "web"
    try:
        html_content = _build_inline_html(web_dir)
    except FileNotFoundError as e:
        print(f"ERROR: {e}")
        sys.exit(1)

    print("Configurador Comfutech Monitor")
    print(f"  Proyecto:    {project_root}")
    print(f"  system.toml: {project_root / 'system.toml'}")
    print(f"  Backend:     {api.system_toml_exists() and 'existente' or 'por crear'}")
    print()

    webview.create_window(
        "Configurador — Comfutech Monitor",
        html=html_content,
        js_api=api,
        width=1200,
        height=900,
        min_size=(900, 600),
        background_color="#0a0e14",
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()