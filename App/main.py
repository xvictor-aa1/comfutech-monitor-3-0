#!/usr/bin/env python3
"""
Launcher pywebview — Comfutech Monitor.

Aplicación standalone que abre el sistema Django en una ventana
nativa (sin navegador). Flujo:

  1. Pantalla inicial: input para la URL/IP del servidor Django.
  2. Verificación TCP en tiempo real (debounce).
  3. Botón "Conectar" (solo habilitado si el TCP check pasa).
  4. Al conectar: guarda la URL en `App/config.toml` y navega a Django.
  5. Menú "Archivo → Cambiar servidor (Ctrl+L)" vuelve al launcher.
  6. Menú "Ver → Recargar (F5) / Pantalla completa (F11)".

Uso:
    python App/main.py

Requisitos:
    pip install pywebview

Notas de compatibilidad (pywebview 6.2.1, Windows WinForms):
  · Los imports de menú van por `webview.menu` (submódulo), NO por
    `webview` directamente. `webview.MenuAction` NO existe.
  · Los atributos internos de la `js_api` DEBEN empezar por `_`. Si
    se llaman `window`, `saved_url`, etc. (sin guion bajo), pywebview
    los inspecciona recursivamente y entra en un bucle infinito
    imprimiendo `AccessibilityObject.Bounds.Empty...` (bug conocido
    del backend WinForms).
"""
import argparse
import logging
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

# ============================================================
# FIX: sys.path para que `import config` funcione tanto con
# `python App/main.py` como con `python -m App.main`.
# ============================================================
_SCRIPT_DIR = Path(__file__).resolve().parent       # .../App/
_PROJECT_PARENT = _SCRIPT_DIR.parent                # .../proyecto/
if str(_PROJECT_PARENT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_PARENT))
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

try:
    import webview
    from webview.menu import Menu, MenuAction, MenuSeparator  # FIX: submódulo
except ImportError as e:
    print(f"ERROR importando pywebview: {e}")
    print("Instala con: pip install pywebview")
    sys.exit(1)

import config  # noqa: E402

log = logging.getLogger(__name__)


# ============================================================
# HELPERS DE URL
# ============================================================
def _normalize_input_url(raw: str) -> str:
    """Normaliza la URL: añade http:// si falta, quita espacios."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "http://" + raw
    return raw


def _resolve_target(url: str) -> dict | None:
    """Parsea la URL y devuelve {url, host, port, scheme, explicit_port}."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except Exception:
        return None
    host = parsed.hostname
    if not host:
        return None

    scheme = (parsed.scheme or "http").lower()
    explicit_port = parsed.port is not None
    port = parsed.port if explicit_port else (443 if scheme == "https" else 80)

    canonical = f"{scheme}://{host}"
    if explicit_port:
        canonical += f":{port}"
    if parsed.path and parsed.path != "/":
        canonical += parsed.path

    return {
        "url": canonical,
        "host": host,
        "port": port,
        "scheme": scheme,
        "explicit_port": explicit_port,
    }


def _tcp_check(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    """TCP connect al host:port. Devuelve (ok, mensaje)."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True, f"Servidor alcanzable en {host}:{port}"
    except socket.timeout:
        return False, f"Timeout conectando a {host}:{port}"
    except ConnectionRefusedError:
        return False, f"Conexión rechazada en {host}:{port}"
    except socket.gaierror:
        return False, f"No se pudo resolver el host '{host}'"
    except Exception as e:
        return False, f"Error: {e}"


# ============================================================
# APP (API expuesta a JS)
# ============================================================
class LauncherAPI:
    """
    API expuesta a JS vía `window.pywebview.api`.

    ⚠️ REGLA CRÍTICA: todos los ATRIBUTOS internos deben empezar
    por `_` (`_window`, `_launcher_html`, `_saved_url`). Si no,
    pywebview los inspecciona recursivamente y en Windows WinForms
    se mete en `.native.AccessibilityObject.Bounds` → bucle
    infinito de `.Empty`.

    Los MÉTODOS públicos (sin `_`) sí se exponen a JS como
    `window.pywebview.api.<metodo>()`.
    """

    def __init__(self):
        self._window = None
        self._launcher_html = ""
        self._saved_url = config.load_url()

    # ------------------------------------------------------------
    # CONFIGURACIÓN / ESTADO
    # ------------------------------------------------------------
    def get_saved_url(self) -> dict:
        """Devuelve la URL guardada (para pre-rellenar el input)."""
        return {"ok": True, "url": self._saved_url}

    # ------------------------------------------------------------
    # TCP CHECK
    # ------------------------------------------------------------
    def check_connection(self, raw_url: str) -> dict:
        """
        Verifica con TCP connect si el servidor Django está alcanzable.

        Si la URL no tenía puerto explícito y era http, reintenta con
        HTTPS:443 como fallback (útil para Codespaces y dominios cloud).
        """
        import time
        start = time.time()

        url = _normalize_input_url(raw_url)
        target = _resolve_target(url)
        if not target:
            return {
                "ok": False, "url": "",
                "message": "URL inválida. Revisa el formato.",
                "latency_ms": int((time.time() - start) * 1000),
            }

        ok, msg = _tcp_check(target["host"], target["port"])
        latency = int((time.time() - start) * 1000)

        if ok:
            return {"ok": True, "url": target["url"], "message": msg, "latency_ms": latency}

        # Fallback HTTPS:443 si no había puerto explícito y era http
        if not target["explicit_port"] and target["scheme"] == "http":
            ok2, msg2 = _tcp_check(target["host"], 443)
            latency = int((time.time() - start) * 1000)
            if ok2:
                https_url = f"https://{target['host']}"
                try:
                    parsed = urlparse(url)
                    if parsed.path and parsed.path != "/":
                        https_url += parsed.path
                except Exception:
                    pass
                return {
                    "ok": True, "url": https_url,
                    "message": f"{msg2} (detectado como HTTPS)",
                    "latency_ms": latency,
                }

        return {"ok": False, "url": target["url"], "message": msg, "latency_ms": latency}

    # ------------------------------------------------------------
    # CONNECT (sin load_url — la navegación la hace el JS)
    # ------------------------------------------------------------
    def connect(self, raw_url: str) -> dict:
        """
        Valida y guarda la URL. **NO navega** — la navegación la hace
        el JS con `window.location.href`.

        ¿Por qué? Si llamamos `self._window.load_url()` aquí, la
        webview navega ANTES de que pywebview pueda retornar el valor
        al callback JS. Al navegar, el contexto JS del launcher se
        destruye y pywebview intenta llamar
        `_returnValuesCallbacks.connect.<id>` en un contexto donde ya
        no existe → `JavascriptException: connect.<id> is not a function`.

        Delegando la navegación al JS, el flujo es:
          1. JS llama `connect(url)`.
          2. Python valida + guarda + retorna `{ok, url}`.
          3. pywebview llama al callback JS con el resultado.
          4. JS hace `window.location.href = url` (navegación limpia).
        """
        check = self.check_connection(raw_url)
        if not check["ok"]:
            return {
                "ok": False,
                "error": check["message"],
                "url": check["url"],
            }

        url = check["url"]
        try:
            config.save_url(url)
            self._saved_url = url
        except Exception as e:
            log.exception("Error guardando URL en App/config.toml")
            return {
                "ok": False,
                "error": f"No se pudo guardar la configuración: {e}",
                "url": url,
            }

        return {"ok": True, "url": url}

    # ------------------------------------------------------------
    # VOLVER AL LAUNCHER
    # ------------------------------------------------------------
    def go_home(self) -> dict:
        """Vuelve a la pantalla del launcher."""
        if not self._window:
            return {"ok": False, "error": "Ventana no disponible"}
        try:
            self._window.load_html(self._launcher_html)
            return {"ok": True}
        except Exception as e:
            log.exception("Error volviendo al launcher")
            return {"ok": False, "error": str(e)}


# ============================================================
# HELPERS DE HTML
# ============================================================
def _build_inline_html(web_dir: Path) -> str:
    """Lee index.html y embebe style.css + app.js inline."""
    index = web_dir / "index.html"
    css = web_dir / "style.css"
    js = web_dir / "app.js"
    if not index.exists():
        raise FileNotFoundError(f"Falta {index}")
    html = index.read_text(encoding="utf-8")
    html = html.replace("/* __INLINE_CSS__ */",
                        css.read_text(encoding="utf-8") if css.exists() else "")
    html = html.replace("// __INLINE_JS__",
                        js.read_text(encoding="utf-8") if js.exists() else "")
    return html


# ============================================================
# MENÚ
# ============================================================
def _build_menu(api: LauncherAPI) -> list:
    """
    Construye el menú nativo.

    Usa `Menu`, `MenuAction`, `MenuSeparator` importados desde
    `webview.menu` (NO desde `webview` directamente). Los callbacks
    aceptan `*a, **kw` por compatibilidad entre plataformas.
    """
    def reload_current(*a, **kw):
        try:
            if api._window:
                current = api._window.evaluate_js("window.location.href")
                if current:
                    api._window.load_url(current)
        except Exception:
            pass

    def toggle_fullscreen(*a, **kw):
        try:
            if api._window:
                api._window.toggle_fullscreen()
        except Exception:
            pass

    def show_about(*a, **kw):
        try:
            if api._window:
                api._window.create_confirmation_dialog(
                    "Acerca de",
                    "Comfutech Monitor Launcher\n\n"
                    "Acceso sin navegador al sistema de monitoreo.\n\n"
                    "Versión 1.0.0",
                )
        except Exception:
            pass

    def quit_app(*a, **kw):
        try:
            if api._window:
                api._window.destroy()
        except Exception:
            pass

    def go_home(*a, **kw):
        api.go_home()

    return [
        Menu("Archivo", [
            MenuAction("Cambiar servidor...", go_home),
            MenuSeparator(),
            MenuAction("Salir", quit_app),
        ]),
        Menu("Ver", [
            MenuAction("Recargar", reload_current),
            MenuAction("Pantalla completa", toggle_fullscreen),
        ]),
        Menu("Ayuda", [
            MenuAction("Acerca de...", show_about),
        ]),
    ]


# ============================================================
# MAIN
# ============================================================
def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(asctime)s %(name)s %(message)s",
    )

    parser = argparse.ArgumentParser(
        description="Launcher pywebview para Comfutech Monitor",
    )
    parser.add_argument("--debug", action="store_true",
                        help="Activa devtools del WebView2")
    args = parser.parse_args()

    web_dir = Path(__file__).resolve().parent / "web"
    try:
        launcher_html = _build_inline_html(web_dir)
    except FileNotFoundError as e:
        print(f"ERROR: {e}")
        sys.exit(1)

    api = LauncherAPI()
    api._launcher_html = launcher_html

    print("Launcher Comfutech Monitor")
    print(f"  URL guardada: {api._saved_url}")
    print(f"  Config:       {config.CONFIG_PATH}")
    print()

    menu_items = _build_menu(api)

    kwargs = dict(
        title="Comfutech Monitor",
        html=launcher_html,
        js_api=api,
        width=1280,
        height=820,
        min_size=(900, 600),
        background_color="#0a0e14",
    )
    if menu_items:
        kwargs["menu"] = menu_items

    try:
        api._window = webview.create_window(**kwargs)
    except TypeError:
        # Backend sin soporte de `menu` (GTK, etc.)
        kwargs.pop("menu", None)
        api._window = webview.create_window(**kwargs)

    # Ctrl+L re-inyectado en cada página cargada
    def _on_loaded():
        try:
            api._window.evaluate_js("""
                (function() {
                    if (window._cfLauncherBound) return;
                    window._cfLauncherBound = true;
                    document.addEventListener('keydown', function(e) {
                        if (e.ctrlKey && (e.key === 'l' || e.key === 'L')) {
                            e.preventDefault();
                            if (window.pywebview && window.pywebview.api) {
                                window.pywebview.api.go_home();
                            }
                        }
                    });
                })();
            """)
        except Exception:
            pass

    try:
        api._window.events.loaded += _on_loaded
    except Exception:
        pass

    webview.start(debug=args.debug)


if __name__ == "__main__":
    main()