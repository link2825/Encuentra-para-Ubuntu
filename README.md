# Encuentra para Ubuntu

![Encuentra: búsqueda de aplicaciones y archivos](docs/capturas/01-encuentra.png)

**Última versión publicada: 0.8.12** · Ubuntu 26.04 · GTK 4 y libadwaita

[Paquete Debian `0.8.12-1`](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.12) · [Actualizaciones para Ubuntu 26.04](docs/ACTUALIZACIONES.md) · [Resultados de pruebas](docs/PRUEBAS-ACTUALIZACIONES.md)

Encuentra es un buscador de archivos, carpetas y aplicaciones para Ubuntu. Utiliza un índice SQLite local y permite incluir carpetas del equipo y ubicaciones de red SMB/GVfs.

## Capturas

| Búsqueda de archivos y carpetas | Búsqueda de documentos |
| --- | --- |
| ![Búsqueda por nombre](docs/capturas/02-encuentra.png) | ![Resultados de documentos](docs/capturas/03-encuentra.png) |

![Encuentra en el lanzador de aplicaciones de GNOME](docs/capturas/04-encuentra.png)

## Instalación

Para una instalación nueva, descarga el DEB y `SHA256SUMS` del [Release 0.8.12](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.12). Desde el directorio de descarga, verifica la suma e instala el paquete.

```bash
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  sha256sum --check SHA256SUMS
  sudo apt install ./encuentra_0.8.12-1_all.deb
)
```

## Próxima versión estable

Encuentra 0.8.13-1 incorpora consulta de actualizaciones sin contraseña, novedades autenticadas y opciones de instalación manual y automática. Consulta el [historial de cambios](CHANGELOG.md) y las [pruebas y recuperación](docs/PRUEBAS-ACTUALIZACIONES.md).

## Evolución del rendimiento

![Medianas de CPU, memoria RSS y memoria PSS con Configuración visible](docs/rendimiento-0.8.13.svg)

Las tres versiones se midieron con la misma sesión gráfica virtual en Link28, Configuración visible y una configuración de prueba sin carpetas indexadas. Cada métrica usa su propia escala con origen en cero. Consulta el [protocolo y las mediciones preliminares](docs/RENDIMIENTO.md) y el [CSV de la comparación](docs/rendimiento-0.8.13.csv).

## Uso

- Abre Encuentra desde el menú de aplicaciones o mediante el atajo configurado.
- Escribe para buscar archivos, carpetas y aplicaciones.
- Abre Configuración para añadir o quitar carpetas y unidades indexadas.
- Utiliza **Actualizar índice** para revisar los elementos de las ubicaciones configuradas.
- En Atajos de teclado, haz clic en el campo, pulsa una combinación y selecciona **Guardar**.

## Índice y configuración

Los datos del usuario se conservan en `~/.local/share/busca-ai/`. La base de datos es `files.db` y la configuración se guarda en `config.json`. No borres esos archivos para actualizar la aplicación.

## Estado de la versión

Se verificó en Ubuntu que una unidad de pruebas tenía 3,222 elementos en disco y los mismos 3,222 elementos registrados en SQLite, sin faltantes ni registros obsoletos. La interfaz GTK 4, las búsquedas y el icono transparente se comprobaron visualmente. La detección de conflictos con atajos globales de GNOME no está garantizada para todas las extensiones.

## Compilación del paquete

El directorio `packaging/` contiene la estructura extraída del paquete Debian de esta versión. Para reconstruirlo:

```bash
./build-deb.sh
```

Consulta la [guía de uso](docs/GUIA.md) y el [procedimiento de recuperación](docs/ACTUALIZACIONES.md#recuperación-de-test1).
