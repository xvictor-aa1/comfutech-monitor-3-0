# Comfutech Monitor Launcher

Aplicación standalone con **pywebview** que abre el sistema
Comfutech Monitor (Django) en una ventana nativa, sin necesidad de
navegador.

## ¿Qué hace?

1. Al abrir: muestra una pantalla de configuración con:
   - Input para la URL/IP del servidor Django.
   - Verificación TCP automática (debounce 500ms).
   - Indicador visual (verde = OK, rojo = FAIL).
   - Botón "Conectar" (solo habilitado cuando el check pasa).
2. Al conectar: guarda la URL en `App/config.toml` y navega a Django.
3. Dentro de Django: la webview se comporta como un navegador normal.
4. Menú **Archivo → Cambiar servidor (Ctrl+L)** vuelve al launcher.

## Requisitos

```bash
pip install pywebview