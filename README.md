# Encuentra para Ubuntu

**Español** · [English](README.en.md)

Encuentra es un buscador de escritorio para Ubuntu. Desde una sola barra puedes abrir aplicaciones instaladas y localizar **archivos y carpetas** en el equipo, en un **NAS por SMB/GVfs** o en ubicaciones ya montadas con **rclone**. El índice SQLite guarda nombres, rutas y fechas de modificación.

**Versión estable 0.8.13-1** · Ubuntu 26.04 · GTK 4 y libadwaita

[Descargar DEB](https://github.com/link2825/Encuentra-para-Ubuntu/releases/download/v0.8.13/encuentra_0.8.13-1_all.deb) · [SHA-256](https://github.com/link2825/Encuentra-para-Ubuntu/releases/download/v0.8.13/SHA256SUMS) · [Notas de lanzamiento](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.13) · [Repositorio APT firmado](https://link2825.github.io/Encuentra-para-Ubuntu/)

[![Descargas del DEB 0.8.13-1 en GitHub Releases](https://img.shields.io/github/downloads/link2825/Encuentra-para-Ubuntu/v0.8.13/encuentra_0.8.13-1_all.deb?label=descargas%20del%20DEB)](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.13)

![Barra de búsqueda de Encuentra para Ubuntu](docs/capturas/01-encuentra.png)

## Qué puedes buscar

| Fuente | Cómo usarla |
| --- | --- |
| Archivos y carpetas locales | Añade las ubicaciones que quieras indexar desde Configuración. |
| Aplicaciones instaladas | Escribe el nombre para encontrar y abrir una aplicación. |
| NAS y carpetas SMB | Conecta el recurso SMB con tu sesión de Ubuntu y añádelo a Configuración. |
| Montajes rclone | Añade el punto de montaje como carpeta indexada y mantenlo disponible al indexar o abrir archivos. |

Abre Encuentra desde el menú de aplicaciones o asigna un atajo en Configuración. Usa **Actualizar índice** después de añadir una ubicación. [Manual de uso](docs/MANUAL.md)

## Instalar y actualizar

Descarga el DEB y `SHA256SUMS` en la misma carpeta y ejecuta:

```bash
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  sha256sum --check SHA256SUMS
  sudo apt install ./encuentra_0.8.13-1_all.deb
)
```

La guía de autenticidad explica cómo comprobar el paquete contra el índice firmado. Una vez configurado el [origen estable](docs/ACTUALIZACIONES.md#activar-actualizaciones-desde-github), puedes consultar novedades en Configuración e instalar manualmente o dejar que systemd haga la instalación cuando esté habilitada. El intervalo normal de comprobación es de 24 horas. [Verificación de autenticidad](docs/VERIFICACION-0.8.13.md)

## Capturas de pantalla

| Archivos y carpetas | Documentos |
| --- | --- |
| ![Resultados de una búsqueda por nombre](docs/capturas/02-encuentra.png) | ![Búsqueda de documentos con vista de resultados](docs/capturas/03-encuentra.png) |

![Encuentra en el menú de aplicaciones de GNOME](docs/capturas/04-encuentra.png)

## Evolución del rendimiento

![CPU, memoria RSS y memoria PSS con Configuración visible](docs/rendimiento-0.8.13.svg)

Con **Configuración visible** y bajo condiciones equivalentes en Link28, la mediana de CPU bajó del **99,91 % al 0,08 % de un núcleo** entre 0.8.12-1 y 0.8.13-1. Las tres versiones se midieron en la misma sesión gráfica virtual, con tres muestras por versión y un perfil de prueba sin ubicaciones indexadas. La memoria se mantuvo en un rango similar. [Protocolo y mediciones preliminares](docs/RENDIMIENTO.md) · [Datos CSV](docs/rendimiento-0.8.13.csv)

## Problema conocido y recuperación

Cuando falta espacio para descargar una actualización, Encuentra puede mostrar un mensaje genérico de descarga. APT detiene la operación y el diario del actualizador indica la causa. El ajuste del mensaje queda pendiente para una versión posterior.

El índice y las preferencias se guardan en `~/.local/share/busca-ai/`. Conserva esa carpeta al actualizar o recuperar la aplicación. [Versiones anteriores](https://github.com/link2825/Encuentra-para-Ubuntu/releases) · [Recuperación](docs/ACTUALIZACIONES.md#recuperación-de-test1) · [Pruebas de 0.8.13-1](docs/PRUEBAS-ACTUALIZACIONES.md#0813-1-estable)

## Compilar

Ejecuta `./build-deb.sh` para reconstruir el paquete. El código instalado y los metadatos Debian se encuentran en `packaging/`.
