# Guía de Encuentra

## Inicio rápido

Abre Encuentra desde GNOME o con el atajo que hayas guardado. Escribe en
la barra para buscar aplicaciones, archivos, carpetas y resultados de la tienda.

![Barra de búsqueda de Encuentra sobre el escritorio](capturas/0.8.14/01-barra.png)

## Búsqueda inteligente

Abre la ayuda con **?** para ver ejemplos de fechas, tipos, tamaños y
ubicaciones. Con el prefijo `ia` puedes combinar esos filtros en una sola consulta.

![Ayuda de búsqueda inteligente con ejemplos](capturas/0.8.14/03-ayuda-inteligente.png)

![Resultados filtrados por nombre, tipo DOCX y año](capturas/0.8.14/04-resultados-inteligentes.png)

## Archivos y carpetas

Los resultados pueden incluir archivos de ubicaciones locales y SMB.

![Resultados de una búsqueda en ubicaciones locales y SMB](capturas/0.8.14/10-resultados-locales-y-smb.png)

El menú de un resultado permite abrir su ubicación, copiar el archivo o su
ruta y ver sus propiedades.

![Menú de acciones de un resultado](capturas/0.8.14/08-menu-de-acciones.png)

Al seleccionar un resultado, el panel inferior muestra la ubicación, el
tamaño y las fechas disponibles.

![Resultado seleccionado con su panel de detalles](capturas/0.8.14/09-detalles.png)

## Carpetas indexadas

Añade las ubicaciones locales o SMB/GVfs desde **Configuración → General**.
Encuentra guarda la lista en `~/.local/share/busca-ai/config.json`.

![Lista de carpetas locales y SMB en Configuración](capturas/0.8.14/07-carpetas.png)

## Indexación

La sección **Indexación** muestra el estado del recorrido, el total de
archivos y carpetas por tipo de ubicación y las tareas pendientes. El índice
SQLite se guarda en `~/.local/share/busca-ai/files.db`.

![Estado de indexación y recuento de ubicaciones locales y remotas](capturas/0.8.14/06-indexacion.png)

## Atajos de teclado

En **Configuración → General → Atajos de teclado**, haz clic en el campo
de captura, pulsa la combinación y guarda. Los atajos que reserva GNOME
pueden ejecutarse antes de que Encuentra reciba el evento.

![Configuración del atajo y teclas para usar Encuentra](capturas/0.8.14/05-atajos.png)

## Mantenimiento

No elimines `~/.local/share/busca-ai/` durante una actualización. Comprueba las unidades montadas antes de iniciar la indexación. Para ver los archivos registrados de una unidad, consulta la tabla `files` en SQLite usando su campo `path`.

## Verificación histórica de 0.8.10-2

Paquete: `encuentra_0.8.10-2_all.deb`. Se comprobó la coincidencia de 3,222 elementos entre una unidad montada y el índice. Se verificó visualmente la búsqueda de aplicaciones, archivos y documentos en GNOME.

## Actualización en segundo plano de carpetas SMB

Puedes agregar varias carpetas SMB desde Configuración sin que se inicie
un recorrido al agregar cada una. Al cerrar Configuración, Encuentra ofrece
**Indexar ahora** para recorrer solo las carpetas nuevas o **Esperar** a que
se cumpla el intervalo de repaso, 60 minutos de forma predeterminada.
El botón **Indexar** de Configuración también inicia el lote pendiente.

Los avisos instantáneos son optativos. Para activar avisos o personalizar
el repaso de orígenes ya configurados, puedes editar la entrada
`smb_index` de `~/.local/share/busca-ai/config.json` con Encuentra cerrado:

```json
"smb_index": {
  "minutes": 60,
  "roots": {
    "smb://servidor/recurso/carpeta": "kerberos"
  }
}
```

La clave de cada origen debe coincidir con la ruta de `roots`. Un objeto
`roots` vacía desactiva la función. Retoma la sesión de Encuentra después
de guardar. El intervalo de repaso se puede ajustar entre 1 y 1440 minutos.
El primer repaso se pone en cola después de 30 segundos. Los avisos
pueden actualizar el índice antes de ese primer repaso. Los avisos consultan las carpetas afectadas. El repaso y la
recuperación tras un desbordamiento trabajan con una carpeta por turno.
Si falla una consulta, Encuentra conserva las entradas anteriores.

Los avisos requieren el ejecutable `smbclient`. El modo `kerberos` usa
un ticket del usuario y el modo `guest` se reserva para recursos que
aceptan invitados. La enumeración usa el acceso existente de GIO/GVfs.
Selecciona `repass` para usar el repaso programado con la sesión de GVfs
existente sin abrir un cliente de avisos. Este modo sirve para los
recursos de GVfs autenticados con contraseña. No incluyas credenciales en el URI ni
en el archivo de configuración.

Si el recurso se desmonta, Encuentra intenta montarlo con las credenciales
que GVfs ya tenga guardadas, sin abrir un diálogo de contraseña.

[Manual de smbclient](https://www.samba.org/samba/docs/current/man-html/smbclient.1.html)
