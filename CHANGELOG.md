# Historial de versiones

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
