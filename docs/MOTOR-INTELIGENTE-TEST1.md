# Encuentra 0.8.14 TEST1 · Motor inteligente / Smart search

## Español

Escribe `ia` seguido de una consulta. Por ejemplo, `ia documentos word enero`
busca archivos Word modificados en enero del año actual. La barra de estado muestra
el año interpretado y el alcance del índice. La búsqueda por nombre sin prefijo
conserva su comportamiento anterior.

| Consulta | Qué busca |
| --- | --- |
| `ia fotos excepto png` | Formatos de imagen excepto PNG |
| `ia (pdf o word) contrato` | PDF o Word cuyo nombre contiene un sinónimo de contrato |
| `ia videos tamaño:>2GB` | Videos con más de 2 000 000 000 bytes indexados |
| `ia archivos en descargas orden:tamaño-desc` | Archivos indexados dentro de la carpeta XDG de descargas |
| `ia música de Queen en flac` | FLAC cuyo metadato de artista contiene Queen |
| `ia documentos que contienen presupuesto` | Texto en una muestra acotada de archivos locales compatibles |
| `ia "documentos word enero"` | Texto literal en el nombre, con mayúsculas y acentos |

La modificación es la fecha predeterminada. `dc:` usa creación y `da:` usa
acceso cuando el origen suministra esos datos. Las fechas se interpretan en el
calendario local y el final de un período queda excluido. KB, MB y GB son decimales.
KiB, MiB y GiB son binarios. Los umbrales de tamaños cualitativos se pueden ajustar
en `size_thresholds` del archivo de configuración, en bytes crecientes y positivos.
La modificación, el nombre, la extensión y la ruta de índices antiguos se pueden
buscar sin reindexar. Los atributos nuevos aparecen después de volver a indexar el
origen. Una carpeta vacía exige que se haya comprobado su contenido local durante
la indexación.

Los filtros de red consultan el índice. Para distinguir un proveedor de nube o USB
cuando el índice carece de esa identificación, el origen puede llevar
`search_location` con `drive`, `onedrive`, `dropbox`, `cloud` o `usb`. Los montajes
rclone ya identificados como tales en la configuración se agrupan como nube. Las
consultas diferidas no abren SMB, NAS, FUSE/rclone ni enlaces simbólicos. Solo leen
archivos locales regulares y aplican primero los predicados de SQLite. Límite de
100 candidatos, 2 MiB por archivo y presupuesto de consulta de tres segundos
revisado entre candidatos. Se cancela la búsqueda vieja al escribir una nueva.
Las expresiones regulares requieren `python3-regex`. Los medios requieren
`ffprobe` (paquete `ffmpeg`) y las imágenes compatibles requieren `python3-pil`.

El [vocabulario](../packaging/usr/lib/encuentra/search_vocabulary.json) separa
sinónimos de conceptos relacionados. Busca `SAT` en mayúsculas para el concepto
fiscal. `sat` se interpreta como la abreviatura inglesa del sábado. Se aceptan
paréntesis, exclusión, listas separadas por punto y coma en `ext:` y comodines.
La precedencia de Encuentra es NOT, AND y OR. Agrupa con paréntesis al trasladar
consultas de Everything que combinen operadores.

### Compatibilidad y límites

El [catálogo](../packaging/usr/lib/encuentra/everything_catalog.json) funciona como
matriz por identificador, estado, origen, disponibilidad, ejemplo y referencia de
prueba. La documentación oficial y la lista enlazada alimentan entradas de
funciones, modificadores, propiedades, macros y sintaxis. Las traducciones y
equivalencias de las entradas pendientes pueden estar vacías. Los estados son
`compatible`, `partial`, `pending` y `windows`.

La búsqueda de contenido cubre texto y partes XML seleccionadas de Office y
OpenDocument. PDF, formatos Office binarios, OCR, adjuntos de correo, propiedades
Windows y la búsqueda de contenido remoto siguen pendientes. ZIP y formatos
Office/OpenDocument de contenedor ZIP admiten ciertos recuentos y metadatos si el
contenedor cabe en la muestra. El proveedor multimedia puede omitir archivos que
guardan la información fuera de la muestra inicial. Un atributo inexistente o
ilegible queda como desconocido. Los duplicados se detectan por nombre normalizado
entre rutas distintas. Los formatos RAW, campos EXIF adicionales, varios datos
de correo y los filtros de disponibilidad no tienen cobertura completa.

## English

Enter `ia` followed by a search. `ia documentos word enero` finds Word documents
modified in January of the current year. The status line shows the interpreted
filters. Ordinary filename search keeps its existing behavior.

The engine searches the existing SQLite index using bound parameters. Modified
date is the default. Calendar periods use local time and have an exclusive
end. KB and GB are decimal units. KiB and GiB are binary. Basic metadata is
available after reindexing a source. An unknown size or date remains unknown.

Explicit content and metadata filters first narrow the SQLite candidate set.
Only ordinary, local, indexed files are opened. The search skips remote
sources and symbolic links. Work is bounded to 100 candidates, 2 MiB per file
and a three-second budget checked between candidates. `ffmpeg`, `python3-pil`
and `python3-regex` provide optional multimedia, image and regex features.
The [reference catalogue](../packaging/usr/lib/encuentra/everything_catalog.json)
lists compatible, partial, pending and Windows-specific entries. PDF text, OCR,
legacy Office, attachments and remote content extraction remain pending.
Boolean precedence is NOT, AND, then OR.

## Actualización y recuperación / Upgrade and recovery

Este candidato se distribuye como `0.8.14~test1`. El repositorio firmado de
laboratorio dispone de un índice `testing` separado. Su clave de prueba y las
firmas sirven para validar la transacción en laboratorio. Renueva el índice y
su firma antes de la caducidad de siete días.

1. En una VM desechable, respalda la base con el mecanismo de copia de SQLite o
   cierra la aplicación y el indexador antes de copiar la base y la configuración.
2. Verifica la huella del DEB y la firma del repositorio. Configura el origen
   firmado `testing` solo en el laboratorio y comprueba el canal y la versión en
   Configuración. Consulta [el procedimiento del actualizador](ACTUALIZACIONES.md).
3. Después de instalar, comprueba la presencia de un solo residente, los
   resultados de búsqueda y `PRAGMA quick_check`. Tras un fallo de dpkg,
   conserva el registro y confirma el estado antes de reinstalar el DEB conocido.
   Para volver a estable, usa el DEB autenticado `0.8.13-1`, restaura el origen
   estable en el laboratorio y usa el respaldo únicamente si la base o los
   ajustes requieren recuperación.

Perform the upgrade in a disposable VM. Back up SQLite and settings before
upgrading, verify the package digest and signed testing channel, then confirm
the installed version and index integrity. Keep the authenticated stable package
and the pre-upgrade backup for rollback. Link28 requires a separate authorization
before enabling the channel or removing the existing runtime mask.

## Evidencia y referencias / Evidence and references

[Métricas con 406 375 filas sintéticas](rendimiento-motor-test1.csv).
Las cifras corresponden al motor con la caché de SQLite caliente, sin GTK y sin
lecturas de ficheros. El campo RSS indica el máximo acumulado del proceso por
versión. No representa memoria incremental por consulta.

[Everything Search](https://www.voidtools.com/support/everything/searching/) ·
[Functions](https://www.voidtools.com/support/everything/search_functions/) ·
[Modifiers](https://www.voidtools.com/support/everything/search_modifiers/) ·
[Syntax](https://www.voidtools.com/support/everything/search_syntax/) ·
[Properties](https://www.voidtools.com/support/everything/properties/) ·
[SQLite FTS5](https://www.sqlite.org/fts5.html) ·
[GIO](https://gnome.pages.gitlab.gnome.org/gtk/gio/iface.File.html) ·
[XDG user dirs](https://www.freedesktop.org/projects/xdg-user-dirs/) ·
[rclone mount](https://rclone.org/commands/rclone_mount/) ·
[ffprobe](https://ffmpeg.org/ffprobe.html) ·
[Pillow](https://pillow.readthedocs.io/en/stable/reference/ExifTags.html).

## Revisión del PR de TEST1

La [auditoría por identificador](auditoria-everything-test1.tsv) conserva las
813 entradas y los estados del catálogo. Para las 671 pendientes, cada fila
incluye viabilidad, coste, dependencia y la comprobación que falta. Son
estimaciones técnicas, con 115 entradas aún sin especificación suficiente
para estimar su implementación. Las filas en estado parcial tienen un límite
concreto. Las 78 filas compatibles cuentan con un caso representativo para
validar el análisis, la conversión o los resultados sobre un índice sintético.
La revisión detectó diferencias de sintaxis y composición en `file`, `folder`,
`path`, `parent` y los comodines. La matriz las registra expresamente.

| Viabilidad de las 671 pendientes | Entradas |
| --- | ---: |
| Viables por formato | 157 |
| Requieren especificación | 115 |
| Viables desde SQLite | 105 |
| Viables en el analizador | 70 |
| Viables mediante lectura explícita | 63 |
| Funciones de interfaz o producto | 48 |
| Equivalentes parciales que requieren revisión | 45 |
| Viables según el origen | 42 |
| Equivalencia Linux incierta | 25 |
| Adaptación Linux de ejecutables | 1 |

### Rendimiento de PDF y Word

Se compararon la estable `0.8.13-1`, el commit `e81ba83` y la rama optimizada
con 406 375 filas sintéticas, sin GTK ni acceso remoto. Se copiaron los mismos
datos a cada variante y se ejecutaron 21 repeticiones por consulta con caché
caliente, filtro técnico desactivado y límite 100. El [CSV de esta revisión](rendimiento-test1-pr2.csv)
incluye p50, p95, CPU, RSS máximo del proceso, huellas de resultados ordenados
y `EXPLAIN QUERY PLAN`.

| Consulta | Estable p50 | e81ba83 p50 | Rama optimizada p50 |
| --- | ---: | ---: | ---: |
| PDF | 26,045 ms | 47,763 ms | 1,683 ms |
| Word | 35,483 ms | 48,377 ms | 1,822 ms |
| Extensión con una sola coincidencia | — | 0,014 ms | 0,021 ms |

SQLite usaba `files_ext_modified` para buscar por extensión y construía un
árbol temporal para ordenar todo el conjunto candidato. La rama optimizada
usa primero el índice de extensión para comprobar que puede llenarse la
página. Si hay suficientes filas, prueba las primeras 2 048 del índice
`files_smart_name`. Un resultado que no llena la página se resuelve con la
consulta original. No hay migración de esquema ni cambios de índices.
Las huellas del conjunto ordenado coinciden en los siete casos comparados
con `e81ba83`. Las pruebas cubren paginación, raíces superpuestas, exclusiones
y las búsquedas que requieren la consulta completa. El coste absoluto de
la extensión con una sola coincidencia subió unos 7 µs en esta medición.
Las búsquedas con filtros adicionales y las páginas profundas conservan
el plan general.

### Actualización manual posterior desde la interfaz

El DEB conservado de TEST1 se construyó desde `e81ba83`. La optimización de
esta revisión pertenece al código del PR. Antes de distribuir otro binario
debe prepararse una compilación identificable y volver a validarse. Debian
ordena `0.8.13-1 < 0.8.14~test1 < 0.8.14-1`. El nombre del archivo contiene
`0.8.14-test1`, que como versión Debian literal ordenaría *después* de
`0.8.14-1`.

1. Con autorización para el equipo de destino, conserva una copia verificable de
   SQLite y de su configuración. Guarda también la fuente APT anterior, su
   anillo y la política de actualizaciones. Usa como punto de partida el DEB
   autenticado `0.8.13-1`.
2. Aloja el archivo de laboratorio `testing` en una URL HTTPS independiente
   con certificado de confianza. Verifica la vigencia de `InRelease`, la huella
   del anillo y el SHA-256 de la candidata. El directorio de entrega local aún
   no tiene una URL HTTPS operativa. El aprovisionamiento de la fuente se hace
   con permisos de administrador, fuera de la interfaz. El archivo
   `/etc/encuentra/updates.json` debe indicar la raíz HTTPS en `uri` y
   `"channel":"testing"`. El anillo público dedicado va en
   `/usr/share/keyrings/encuentra-archive-keyring.gpg`, propietario `root:root`
   y modo `0644`. Para la instalación manual deja el temporizador desactivado.
3. Abre **Configuración → Actualizaciones → Buscar actualizaciones**. Comprueba
   que el diálogo muestra **Canal: Pruebas**, **0.8.14 TEST1** y sus novedades.
   En ese diálogo elige **Actualizar ahora** y autoriza Polkit. El actualizador
   valida el DEB, muestra el progreso y pide al residente que se retire justo
   antes de instalar.
4. Tras volver a abrirse **Actualizaciones**, verifica la versión confirmada, el
   aviso de instalación y la conservación de los resultados del índice. Si el
   instalador informa un fallo de dpkg, guarda el registro y consulta
   `dpkg --audit` antes de recuperar. Conserva el DEB estable autenticado fuera
   de la fuente de pruebas para una reversión manual.
5. Cuando termine la prueba, restaura la fuente y el anillo anteriores si
   corresponde y conserva la política previa. En Link28 la intervención,
   incluso el primer cambio de canal, queda sujeta a autorización separada.

El laboratorio verificó autenticación HTTPS/APT y las notas autenticadas,
descarga, instalación, bloqueo de dpkg, fallo de `postinst` y recuperación.
La prueba de migración y reversión confirmó las sumas de SQLite y configuración.
El ciclo gráfico integral de Polkit, reinstancia y notificación queda pendiente
de aceptación en una sesión gráfica aislada.

[SQLite EXPLAIN QUERY PLAN](https://sqlite.org/eqp.html) ·
[Orden de versiones Debian](https://www.debian.org/doc/debian-policy/ch-controlfields.html#version) ·
[APT Secure](https://manpages.debian.org/testing/apt/apt-secure.8.en.html).

## Cobertura añadida en 0.8.14 TEST4

| Consulta | Alcance comprobado |
| --- | --- |
| `stem:informe`, `nombre-sin-extension:informe` | Busca sobre el nombre sin la última extensión. En una carpeta usa el nombre completo. |
| `name-length:>15`, `namelen:>15`, `longitud-nombre:>15`, `len:>15` | Predicado numérico sobre la longitud del nombre ya indexado. |
| `full-path-length:>30`, `fullpathlen:>30`, `longitud-ruta:>30`, `path:len:>30` | Predicado numérico sobre la ruta completa tal como se guardó en SQLite. |
| `path-part:/documentos`, `directorio-padre:/documentos` | Alias del filtro de carpeta padre de Encuentra. Busca una subcadena de la ruta superior almacenada. |

Las longitudes se cuentan en puntos de código Unicode en SQLite. Voidtools
documenta UTF-16 para `full-path-length:`. La composición de `len:` con
cualquier propiedad queda pendiente. Los resultados de extensiones, grupos,
negación y predicados combinados se verifican con rutas locales y registros SMB
sintéticos. Los argumentos se pasan como parámetros de SQLite.

[Matriz TEST4](auditoria-everything-test4.tsv) ·
[Funciones de Everything](https://www.voidtools.com/support/everything/search_functions/) ·
[Modificadores de Everything](https://www.voidtools.com/support/everything/search_modifiers/)
