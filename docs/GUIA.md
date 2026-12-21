# Guía de Encuentra 0.8.10-2

## Funciones

1. **Búsqueda:** localiza archivos, carpetas y aplicaciones mediante el campo principal. La interfaz muestra resultados por categorías.
2. **Fuentes:** desde Configuración se añaden carpetas locales y rutas SMB/GVfs; las fuentes configuradas quedan guardadas en `~/.local/share/busca-ai/config.json`.
3. **Indexación:** utiliza SQLite (`~/.local/share/busca-ai/files.db`). El botón Actualizar índice solicita la revisión de las fuentes. En esta versión, el indicador de progreso puede no reflejar inmediatamente la actividad.
4. **Atajo:** haz clic en el campo de captura, pulsa la combinación y guarda. Los atajos reservados por GNOME pueden ejecutarse antes de que la aplicación reciba el evento.
5. **Icono:** se conserva el diseño de carpetas y lupa, con fondo exterior transparente.

## Mantenimiento

No elimines `~/.local/share/busca-ai/` durante una actualización. Comprueba las unidades montadas antes de iniciar la indexación. Para ver los archivos registrados de una unidad, consulta la tabla `files` en SQLite usando su campo `path`.

## Verificación de la versión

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
