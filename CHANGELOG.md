# Historial de versiones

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
