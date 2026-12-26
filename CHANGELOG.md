# Historial de versiones

## 0.8.16

### Cambios importantes

- La búsqueda en la tienda Snap queda desactivada de inicio, porque envía a Snap Store el texto escrito. Se activa en Configuración → General.

### Correcciones de errores

- Una carpeta vacía o desmontada conserva su índice anterior.
- Un nombre de archivo que no es UTF-8 se omite sin detener la indexación.
- Las carpetas quitadas de Configuración dejan de aparecer en los resultados.
- Un archivo incluido en dos carpetas indexadas aparece una sola vez.
- Los nombres de carpeta con «&» se muestran completos en Configuración.

### Mejoras de rendimiento

- La búsqueda por nombre aprovecha el índice y se cancela al seguir escribiendo.
- La indexación guarda por lotes y la consulta de atributos ya no espera a que termine.
- Al redibujar los resultados se reutilizan los atributos ya consultados.
- Una actualización aplazada se reintenta cada 15 minutos en lugar de cada minuto.

### Problemas conocidos

- Una carpeta que se vació con Encuentra cerrado conserva sus entradas anteriores y queda como recorrido parcial.
- Un disco desmontado dentro de una carpeta indexada pierde sus entradas en el siguiente recorrido.

## 0.8.15-3

### Correcciones de errores

- Usa el gestor de archivos disponible para abrir las propiedades en sistemas sin Nautilus.

- «Copiar ruta de la carpeta» copia la carpeta que contiene el archivo, en rutas locales y SMB.
- «Copiar» confirma el contenido copiado y permite pegar el archivo en Archivos.
- Encuentra y su notificador se identifican con su nombre e icono en Recursos.

## 0.8.15-2

### Correcciones de errores

- «Copiar ruta de la carpeta» copia la ubicación que contiene el archivo en rutas locales y SMB.
- «Propiedades del archivo» abre el diálogo de propiedades del gestor de archivos.
- Mejora la integración de «Copiar» con Archivos y confirma qué se ha copiado al portapapeles.
- Identifica los procesos de usuario de la aplicación como Encuentra en las listas de procesos de Linux.
- Asocia la aplicación residente y el notificador con el icono de Encuentra mediante el identificador de escritorio.

## 0.8.14

### Mejoras

- Amplía la búsqueda inteligente con filtros de tamaño, fecha, extensión y nombre de archivo.
- Mantiene el índice local al día y agrupa las nuevas ubicaciones SMB para indexarlas juntas o esperar el repaso programado.
- Muestra el avance de los recorridos manuales y el resumen de ubicaciones y metadatos en Configuración.

### Correcciones de errores

- Conserva las entradas del índice cuando un recorrido queda incompleto. «Indexar todas» retira las entradas de ubicaciones eliminadas de Configuración.
- Aísla las consultas a la tienda Snap y mejora el contraste y la legibilidad de la interfaz.
- Mejora la presentación de las actualizaciones y admite revisiones Debian en el canal de pruebas.

## 0.8.14~test5

### Correcciones de errores

- Añade una versión puente para que TEST4-4 pueda actualizar por el canal de pruebas.
- El canal de pruebas admite revisiones Debian y candidatos que ordenan después de TEST5 y antes de la versión estable.

## 0.8.14~test4-6

### Correcciones de errores

- «Indexar todas» elimina del índice las entradas de ubicaciones retiradas de Configuración, incluidos sus metadatos y su historial de indexación.

## 0.8.14~test4-5

### Correcciones de errores

- Configuración distingue las ubicaciones configuradas de las entradas que el índice conserva para ubicaciones retiradas.

## 0.8.14~test4-4

### Mejoras

- Agrupa las nuevas carpetas SMB. Al cerrar Configuración, permite indexarlas inmediatamente o esperar el repaso programado.

## 0.8.14~test4-3

### Mejoras

- Actualiza el índice al detectar altas, renombres y borrados en carpetas locales.
- Muestra una barra de progreso al iniciar un recorrido manual.
- Admite avisos SMB con Kerberos o invitado y repaso programado por recurso con la conexión existente de GVfs.

## 0.8.14~test4-2

### Correcciones de errores

- Recupera la paleta morada de Encuentra con texto de alto contraste y Configuración oscura.
- Muestra la pestaña Actualizaciones completa y mantiene visible el número de versión.

## 0.8.14~test4-1

### Mejoras

- La integración con GNOME Shell coloca la ventana principal a un cuarto de la altura del área de trabajo al abrirla. Se habilita por usuario en GNOME 50.

### Correcciones de errores

- Encuentra adapta el contraste al tema claro u oscuro.
- Un recorrido parcial conserva las entradas del índice y la tienda Snap busca por separado.

## 0.8.14~test4

### Mejoras

- Configuración muestra cobertura de metadatos, totales por tipo de ubicación y progreso del trabajo pendiente.
- El motor admite filtros por nombre sin extensión y longitud de nombre o ruta con alias en español e inglés.

### Correcciones de errores

- Encuentra agrupa aperturas consecutivas y limita los reintentos si GTK falla de forma repetida.
- Los montajes FUSE de un dispositivo NTFS identificado permiten completar metadatos locales.
- El actualizador muestra notas desplazables, identifica el canal de laboratorio y presenta el avance de descarga en bytes.

## 0.8.14~test3

### Correcciones de errores

- Completa en lotes reanudables los metadatos locales de índices anteriores. Conserva las búsquedas y los registros del índice, y distingue un tamaño desconocido de cero bytes.
- Reutiliza los metadatos obtenidos al seleccionar un resultado sin iniciar un recorrido de SMB o del NAS. Las fichas pendientes de una lectura siguen como desconocidas.
- Aplica una unidad compartida a ambos extremos de intervalos como «entre 5 y 100 MB». Las fechas desconocidas no pasan un filtro de fecha negado.
- Conserva las optimizaciones de las primeras páginas de PDF y Word de TEST2.

## 0.8.14~test1

### Nuevas funcionalidades

- El modo inteligente interpreta tipos documentales, fechas locales, tamaños, ubicaciones y expresiones agrupadas sin servicios externos.
- Muestra los filtros interpretados e incluye ayuda de búsqueda y un catálogo versionado de compatibilidad con Everything.
- Amplía el índice con atributos opcionales y limita las búsquedas explícitas de contenido y metadatos multimedia a muestras locales.

### Correcciones de errores

- Calcula los iconos a partir del nombre indexado y procesa los metadatos SMB/GVfs en un trabajador independiente. Las búsquedas y las consultas locales conservan su paralelismo.
- Cierra las conexiones SQLite después de las búsquedas, la indexación y la consulta del estado del índice. Evita que los descriptores queden abiertos a la espera del recolector de Python.

## 0.8.13-1

### Nuevas funcionalidades

- Consulta de actualizaciones sin contraseña y notas de lanzamiento autenticadas por el canal APT.
- Instalación manual con progreso y reapertura de Configuración. La instalación programada puede completarse en segundo plano si está habilitada.

### Mejoras

- Diálogo de novedades más amplio, desplazamiento para notas largas y confirmación después de las novedades.
- Versión siempre visible en Configuración. Las compilaciones de prueba se muestran con nombres como «0.8.13 TEST3».
- El residente espera a que terminen las operaciones activas, se vuelve a ejecutar y confirma su versión antes del aviso de finalización.

### Correcciones de errores

- Corregida la repetición del callback de foco que mantenía ocupada la CPU.
- Si falla la configuración del paquete, el actualizador intenta recuperar la versión anterior cuando el canal conserva su DEB autenticado.

## 0.8.13~test3

### Mejoras

- El diálogo de actualización tiene más espacio y permite desplazarse por todas las novedades.
- La pregunta de confirmación aparece después de las notas de lanzamiento.
- La versión permanece visible en el encabezado de Configuración.
- La interfaz presenta las versiones de prueba como «0.8.13 TEST3». APT conserva su formato Debian.

### Validación

- Compilación del canal de pruebas para comprobar la instalación automática y el reinicio del residente.

## 0.8.13~test2

### Mejoras

- La página Actualizaciones muestra un aviso visible con la compilación instalada para identificar el salto a TEST2 tras la actualización manual.

## 0.8.13~test1

### Nuevas funcionalidades

- Consulta manual de actualizaciones sin contraseña con un resultado visible.
- Historial y novedades del canal a partir de los metadatos firmados de APT.

### Mejoras

- Instalación manual inmediata con una ventana de progreso independiente y reapertura de Configuración.
- El residente espera las búsquedas e indexaciones antes de ceder el bloqueo para actualizar.

### Correcciones de errores

- El foco de la búsqueda deja de reprogramar indefinidamente el callback de GTK.
- Migración de los atajos heredados de busca-ai sin tocar atajos ajenos.

## 0.8.12 — estable (`0.8.12-1` en Debian)

- Configuración obtiene su título de la misma versión que usa el paquete Debian. El panel de actualizaciones conserva la versión Debian completa.
- El residente en segundo plano se retira al detectar una actualización aplazada si la búsqueda y Configuración están ocultas y no quedan tareas. Se vuelve a iniciar en segundo plano al terminar la operación.
- La programación conserva el canal estable, el intervalo de 24 horas y las preferencias del usuario.

## 0.8.12~test1

- Recuperación de la interfaz aprobada de 0.8.11~test4.
- Actualizaciones con APT firmado, temporizador dedicado, preferencias GTK y notificaciones de GNOME.
- Migración del paquete anterior y flujo de publicación por canales con retención de versiones.

## 0.8.10-2 — estable

- Interfaz GTK 4/libadwaita y búsqueda de aplicaciones, carpetas y archivos.
- Captura directa de combinaciones de teclado y guardado de atajos.
- Restauración del icono original con transparencia exterior.
- Índice SQLite y fuentes locales/SMB.
- Capturas y documentación actualizadas.

Nota: la detección de conflictos con atajos globales de GNOME puede estar limitada por la captura previa del sistema.
