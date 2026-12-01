# Configurador de `system.toml`

Aplicación standalone con **pywebview** para configurar el archivo
`system.toml` (bootstrap de Django) de Comfutech Monitor.

## ¿Qué hace?

- Interfaz gráfica nativa (ventana) con el mismo estilo que el sistema.
- Lee `system.toml` (si existe) y rellena el formulario.
- Valida los campos antes de guardar (errores + advertencias).
- Hace backup automático a `system.toml.bak` antes de cada guardado.
- Genera `SECRET_KEY` aleatoria con un click.
- Prueba conectividad TCP al host/puerto de la BD.
- Auto-descubre el proyecto subiendo directorios (busca `manage.py`).
- Tema claro/oscuro con persistencia.

## Requisitos

```bash
pip install pywebview tomlkit