# Pruebas de Encuentra 0.8.12~test1

Ejecutadas el 7 de diciembre de 2026 en Ubuntu 26.04.1 LTS, APT 3.2.1ubuntu0.1, dpkg 1.23.7ubuntu1 y systemd 259.9. La instalación principal conservó TEST4.

| Comprobación | Resultado y alcance |
| --- | --- |
| Compilación del DEB y SHA‑256 | Correctas. `dpkg-deb` informó `0.8.12~test1`, arquitectura `all`. |
| Instalación limpia, TEST4 → TEST1, purga y TEST1 → TEST4 | Correctas con los DEB reales, `fakeroot`, `DPKG_ROOT` y una base de dpkg temporal. Las dependencias se representaron con sus registros del equipo. |
| Conservación de SQLite y configuración | Las sumas SHA‑256 de ambos archivos de prueba fueron idénticas antes y después de la actualización y de la reversión. El respaldo de la base real superó `PRAGMA quick_check`. |
| Versiones y canales | APT leyó metadatos firmados reales. Seleccionó una versión superior, rechazó una inferior y separó el paquete TEST del canal estable. Se probaron también los sufijos alfa, beta y RC y el orden de revisiones Debian. |
| Firma inválida y paquete manipulado | APT rechazó un `InRelease` alterado con `BADSIG` y un DEB modificado con `Hash Sum mismatch`. Aceptó la descarga intacta. |
| Repositorio inaccesible | APT devolvió un error por un archivo de repositorio local ausente. |
| Sin Internet y bloqueo de APT | Se clasificó la falta de DNS con un caso controlado. APT rechazó la actualización ante un bloqueo real de dpkg en una raíz temporal y completó la transacción al liberarlo. Queda pendiente probar una red desconectada en VM. |
| Instalación automática por APT | APT descargó TEST1 desde un origen HTTPS local con certificado efímero. La función de instalación del actualizador completó TEST4 → TEST1 con dpkg aislado. |
| Recuperación tras fallo | Un paquete de prueba con `postinst` deliberadamente defectuoso produjo un error real de dpkg. El actualizador informó el fallo y la reinstalación manual dejó TEST1 configurado. |
| Concurrencia e indexación | Un bloqueo compartido real aplazó la instalación simulada. Otra ejecución con el bloqueo de actualizador ocupado devolvió 75. Una transacción simulada con cambios ajenos a Encuentra fue rechazada. |
| Preferencias y frecuencia | Se probaron desactivación de búsquedas, desactivación de instalaciones y cálculo del vencimiento a las 24 horas. Se verificaron las unidades de systemd y la expresión del calendario. |
| Notificaciones | Se probaron activación, desactivación y deduplicación persistente con el envío simulado. Queda pendiente observar el aviso real en GNOME/Wayland. |
| Desinstalación | La purga aislada retiró el actualizador. Los DEB conservaron un solo lanzador instalado durante la actualización. |
| GTK4 y datos locales | La prueba en Xvfb y D-Bus privado abrió Configuración con los valores iniciales, ejercitó la ruta de arranque en segundo plano, guardó y recuperó un atajo en GSettings de memoria, indexó y buscó un archivo local, seleccionó y deseleccionó un resultado, comprobó el botón de menú, el panel de detalles y el tamaño solicitado de la ventana. |
| SMB/GVfs | Se verificó la identificación de una URI SMB y su conversión a `Gio.File`. La sesión aislada no montó un recurso GVfs. |

La suite de actualizaciones ejecutó **11 pruebas**. Xvfb registró avisos de portales GNOME/FUSE y de servicios Wayland ausentes. Las aserciones GTK pasaron con X11 virtual. La integración de Polkit en sesión activa, el ciclo automático iniciado por systemd, una interrupción por apagado, la migración desde un DEB histórico real de `busca-ai` y la entrega HTTPS de Pages requieren la VM de aceptación.

## Reproducción

Desde la raíz del repositorio, con las dependencias de compilación y prueba instaladas.

```bash
./build-deb.sh
scripts/test-updates
scripts/test-gtk
scripts/test-deb-migration /ruta/al/encuentra_0.8.11-test4_all.deb dist/encuentra_0.8.12-test1_all.deb
fakeroot /usr/bin/python3 -B tests/apt-transaction.py /ruta/al/encuentra_0.8.11-test4_all.deb dist/encuentra_0.8.12-test1_all.deb
```

La suite firmada usa una clave de prueba de un día y necesita sockets locales de GnuPG. La prueba de interfaz necesita Xvfb, D-Bus y el esquema de atajos de GNOME. La migración usa `fakeroot` y solo escribe en una raíz temporal. La prueba de APT requiere además OpenSSL y acceso a HTTPS de bucle local.
