# Pruebas de actualizaciones de Encuentra

## Validación de 0.8.12 estable

Ejecutada el 7 de diciembre de 2026 en una VM KVM con Ubuntu 26.04.1, systemd, APT 3.2.1 y GNOME Shell 50.1/Wayland. Hora de Cancún (UTC−05:00).

| Hora | Evidencia |
| --- | --- |
| 11:22:52 | El temporizador inició el servicio de TEST1. APT leyó `InRelease` y `Packages.gz` de la suite `stable`. El estado quedó `deferred`, con TEST1 instalado y `0.8.12-1` pendiente. |
| 11:23:53 y 11:24:54 | El servicio se activó de nuevo. TEST1 mantuvo el bloqueo y siguió instalado. |
| 11:25:19 | El notificador envió a GNOME el aviso de nueva versión. |
| 11:25:20 | Se cerró en la VM el proceso TEST1 en segundo plano, tras comprobar que era el usuario de pruebas y que no había indexador. |
| 11:25:55 | El temporizador inició una nueva comprobación. El servidor HTTPS registró la descarga de `encuentra_0.8.12-1_all.deb`. |
| 11:25:56 | dpkg registró `status installed encuentra:all 0.8.12-1`. systemd registró `Result=success` y `ExecMainStatus=0`. |
| 11:26:19 | El notificador envió a GNOME el aviso de actualización completada. |

Se validó `InRelease` con `gpgv` y se comparó byte por byte el DEB del repositorio con el artefacto de entrega. TEST1 accedió a APT con el anillo exclusivo mediante `Signed-By`. Se instaló la versión estable mediante los disparos del temporizador. El certificado TLS de laboratorio solo estuvo disponible para la unidad de Encuentra.

- **Versiones Debian.** `dpkg --compare-versions` confirmó `0.8.12~test1 < 0.8.12-1 < 0.8.12-2 < 0.8.13-1`.
- **Datos y ajustes.** SQLite y `config.json` de la VM conservaron sus sumas SHA‑256. Se comprobó el atajo guardado con GSettings, un solo lanzador y un único residente al invocar dos veces `--background`.
- **Interfaz instalada.** GTK en Wayland mostró «Configuración de Encuentra — 0.8.12» y «Versión instalada» mostró `0.8.12-1`. Las preferencias mostraron el canal estable, las opciones activadas y 24 horas. Xvfb cubrió además la selección, el menú, el panel y la coordinación de búsquedas pendientes y ventanas abiertas.
- **SMB/GVfs.** Se montó un recurso Samba real de solo lectura en la VM. El motor de Encuentra indexó y encontró un archivo SMB y uno local. SQLite pasó `quick_check` después de la búsqueda.
- **Residente de 0.8.12 estable.** Para verificar el traspaso sin producir otra versión, se sembró en la VM un estado pendiente con la versión ya instalada. El residente cedió su bloqueo, el temporizador comprobó el repositorio y determinó que estaba al día, y el residente volvió a iniciarse con el mismo PID. La prueba conservó un solo residente y no efectuó una segunda instalación.
- **Cierre del laboratorio.** Se detuvo el temporizador de la VM y se retiraron la fuente, el anillo y los dos drop-ins. `systemctl cat` volvió a mostrar la unidad original y el valor predeterminado de comprobación quedó en 24 horas.
- **Notificaciones.** El monitor D-Bus observó un envío original para disponibilidad y otro para finalización. GNOME reenviaba una copia interna de cada mensaje. Ambos avisos quedaron registrados una sola vez en el historial de deduplicación del usuario. TEST1 mostró el aviso de versión disponible durante el aplazamiento. El aplazamiento también consta como estado `deferred`. La notificación de reinicio manual no correspondió a este ciclo.
- **Red.** Se desconectó solo la red del servicio en la VM mediante `PrivateNetwork=yes`. APT registró `Network is unreachable`, Encuentra mostró `offline` y GNOME recibió el aviso de error. Se retiró el aislamiento y la siguiente comprobación del temporizador volvió a `current`. Se adelantó la comprobación con una marca de tiempo antigua del estado de prueba, conservando la preferencia de 24 horas.
- **Polkit.** Se leyó la política efectiva y se comprobó el rechazo de un proceso que no se había autenticado. El ciclo programado terminó sin contraseña tras el aprovisionamiento inicial del administrador en la VM. Queda pendiente confirmar el diálogo interactivo en Link28.
- **Regresión de seguridad.** Pasaron las 11 pruebas automatizadas. APT volvió a rechazar firma inválida, DEB manipulado y repositorio ausente. Se comprobó el filtro estable, el descenso, los bloqueos y la deduplicación. Las pruebas previas en raíz temporal conservan la evidencia de un bloqueo real de dpkg y de recuperación tras un fallo deliberado de `postinst`.

## Evidencia histórica de TEST1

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
