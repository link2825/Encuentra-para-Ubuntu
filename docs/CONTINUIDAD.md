# Continuidad de Encuentra 0.8.12~test1

La rama local `desarrollo/0.8.12-test1` parte de `origin/main` en `14b6b42`. El commit `b2df684` recupera TEST4 sobre ese historial. La rama `recuperacion/test4` y la etiqueta local `recuperacion-0.8.11-test4` conservan la extracción independiente. El directorio inicial de Codex tenía un `.git` vacío. El repositorio recuperado vive en el subdirectorio `desarrollo`.

## Integridad del punto de recuperación

| Elemento | SHA‑256 |
| --- | --- |
| `encuentra_0.8.11-test4_all.deb` | `384e6996daeaea966c9a8353e1fb3c1cb2160a54499472967503c68e07272f6f` |
| `gui_gtk4.py` de TEST4, instalado y extraído del DEB | `e41899da1b05fb54239765aab8d0e40e77dd1189cea5f1593bf94a3cd62f2246` |

La comparación con `origin/main` encontró cambios en la GUI y en la versión del control Debian, las notas de TEST4 y la eliminación de un archivo bytecode versionado. El motor SQLite y el contenido del lanzador coinciden. La rama de trabajo conserva el permiso ejecutable del lanzador en Git y el resto de los archivos documentales del historial oficial.

El DEB original y su extracción están en el directorio hermano `respaldo-test4.LkFtEj`. El respaldo privado de `files.db` y `config.json` vive en `~/.local/share/encuentra-recuperacion/test4.2eidHI`. Se obtuvo con la API de copia de SQLite en modo de lectura, se validó con `quick_check` y se verificó la copia a almacenamiento privado. Los datos personales están fuera de Git y del disco compartido del proyecto.

## Validación pendiente

1. En Ubuntu 26.04 con GNOME/Wayland, instala TEST4 y TEST1 en una VM con un recurso SMB autorizado. Comprueba el comportamiento de la interfaz y las notificaciones de escritorio.
2. Usa un repositorio HTTPS de prueba con una clave exclusiva para validar Polkit, el arranque del ciclo automático por systemd, la pérdida de conectividad y la recuperación tras una interrupción del sistema.
3. Revisa custodia, rotación y respuesta a revocación antes de autorizar la clave de producción. Habilita Pages, prueba el endpoint y activa el repositorio únicamente en equipos autorizados.

Los comandos y resultados están en [Actualizaciones](ACTUALIZACIONES.md), [Seguridad](SEGURIDAD-ACTUALIZACIONES.md) y [Pruebas](PRUEBAS-ACTUALIZACIONES.md).
