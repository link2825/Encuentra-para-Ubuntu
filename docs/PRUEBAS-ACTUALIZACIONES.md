# Pruebas de actualizaciones de Encuentra

## 0.8.13-1 estable

La validación del 7 de diciembre de 2026 reutilizó Ubuntu 26.04.1 en una VM KVM con GNOME Shell 50.1 y un catálogo HTTPS firmado con clave efímera. Se verificó el mismo DEB de la entrega. Los escenarios de dpkg y de almacenamiento se ejecutaron en un disco diferencial de la VM.

| Prueba | Resultado |
| --- | --- |
| TEST3 → 0.8.13-1 por instalación manual | Consulta previa sin privilegios, notas firmadas, denegación real de Polkit y, con la autorización limitada al usuario de la VM, instalación desde el cliente GTK con el temporizador desactivado. Residente estable confirmado y aviso entregado a GNOME. |
| TEST3 → 0.8.13-1 por temporizador | Verificación de 411 398 bytes, estado `complete` y `manual=false`. El residente conservó el PID 3102 y escribió el recibo de la versión nueva. GNOME recibió el aviso. |
| 0.8.12-1 → 0.8.13-1 por temporizador | La versión anterior aplazó mientras el residente tenía su bloqueo. El siguiente pulso descargó e instaló el paquete y confirmó un residente estable. GNOME recibió la notificación. |
| Datos | SQLite y configuración conservaron SHA-256. SQLite superó `quick_check`. Las pruebas en raíces temporales confirmaron instalación limpia, purga y reversión desde ambas versiones. |
| Seguridad | Pasaron 15 pruebas, entre ellas rechazo de firma inválida, metadatos modificados o expirados, DEB alterado, caída del repositorio, versiones inferiores y operaciones APT ajenas a Encuentra. La suite GTK verificó el diálogo y la coordinación con búsquedas activas. |
| `postinst` con fallo controlado | El actualizador intentó configurar el paquete defectuoso y restauró el DEB 0.8.13-1 autenticado. Estado `recovered`, `dpkg --audit` sin hallazgos y SQLite íntegro. |
| Volumen sin espacio suficiente | Un tmpfs de 256 KiB impidió descargar un DEB de 411 kB. APT documentó la falta de espacio y el actualizador conservó la versión instalada y los datos. La clasificación visible fue `download_error`, porque el texto de APT «You don't have enough free space» no coincide con la expresión de clasificación actual. |
| Corte virtual durante `postinst` | La VM arrancó con el paquete de laboratorio a medio configurar. Se recuperó con el DEB 0.8.13-1 tras verificar el SHA-256. `dpkg --audit` quedó limpio y los datos conservaron sus hashes e integridad. La recuperación del corte fue manual. |
| Estabilidad | 180 segundos con Configuración visible y 18 activaciones. Un solo residente sin reinicios, con configuración e índice intactos. |
| SMB/GVfs | 0.8.13-1 montó un recurso Samba real de solo lectura e indexó y encontró los archivos local y remoto sobre una base independiente. |
| Paquete reproducible | Dos compilaciones dieron el mismo DEB. Frente al DEB TEST3, solo difieren `VERSION` y los metadatos del control Debian. |

El aviso de falta de espacio queda como hallazgo de diagnóstico. Se conservó el actualizador de TEST3 aprobado en Link28. La autorización administrativa se probó mediante denegación real y una regla limitada en la VM. El diálogo interactivo y el cambio de canal se reservan para la migración física de Link28. El canal estable público todavía ofrecía 0.8.10-2 y 0.8.12-1. [Migración de Link28](MIGRACION-0.8.13-1.md) · [Rendimiento](RENDIMIENTO.md).


## 0.8.13~test1, rediseño del actualizador

El 7 de diciembre de 2026 se probó el paquete en Ubuntu 26.04.1, APT 3.2.1, systemd 259 y GNOME Shell 50.1/Wayland. La VM usó un archivo HTTPS firmado separado, con certificado restringido al laboratorio. Ofrecía un `0.8.13~test2` fabricado solo para el ejercicio en el canal `testing`.

| Área | Evidencia ejecutada |
| --- | --- |
| Consulta manual | El proceso sin privilegios leyó las notas, el tamaño, la fecha y la versión candidata desde el índice APT firmado. También devolvió `current` al consultar un canal estable de laboratorio sin candidata. |
| Firma y canales | La suite rechazó una firma inválida, un índice de novedades modificado, un paquete manipulado y metadatos expirados. Verificó el rechazo de versiones inferiores, la exclusión de compilaciones preliminares en estable y la ausencia de notas en versiones históricas. |
| Instalación manual | El temporizador estaba inactivo. Polkit denegó el intento inicial. Para el ciclo autorizado se usó temporalmente una regla de Polkit limitada a la acción de Encuentra y al usuario sintético de la VM. La ventana GTK descargó el paquete, Encuentra cedió su bloqueo y reapareció con otra identidad de proceso y la versión nueva. La instalación finalizó a las 16:17:25 en Cancún. |
| Cancelación | Se canceló con 65 536 de 410 996 bytes descargados. Se conservaron la versión anterior y el mismo PID de la aplicación. |
| Instalación automática | El temporizador inició la unidad real a las 16:17:30. El proceso obtuvo el paquete y aguardó un bloqueo compartido de 12 segundos que representaba trabajo protegido. Tras liberarse el bloqueo, instaló a las 16:17:41 y el proceso gráfico volvió a ejecutarse sin interacción. |
| Notificaciones | GNOME recibió el aviso nativo tras confirmar la ejecución de la versión nueva. El monitor mostró una llamada original más su reenvío interno y el historial registró una sola entrega. |
| Recuperación automática | Un paquete firmado de laboratorio falló con código 42 en `postinst`. Después de un intento de configurar únicamente Encuentra, el instalador restauró el DEB anterior que había autenticado y dejó `0.8.13~test1` configurado. |
| Conservación de datos | SQLite y la configuración conservaron sus sumas SHA-256 en las instalaciones y la recuperación. Se comprobó instalación limpia, purga, migración y reversión desde `0.8.12~test1` y `0.8.12-1` en raíces temporales de dpkg. |
| GTK y atajos | Xvfb cubrió el título dinámico de prueba, la migración del atajo heredado, el atajo de otra aplicación intacto, la búsqueda local, la selección y deselección, el menú, el panel, el tamaño y el mecanismo cooperativo de cierre. |
| Compilación | Dos compilaciones dieron un DEB idéntico. El paquete es `encuentra_0.8.13-test1_all.deb`, versión interna `0.8.13~test1`, arquitectura `all`. |
| Canal público | La firma pública se verificó. En estable permanecían `0.8.10-2` y `0.8.12-1`. En Link28 seguía instalado `0.8.12~test1`, con `0.8.12-1` en estado `deferred`. |

Pasaron 15 pruebas de la suite APT y notificaciones. La primera ejecución señaló expectativas antiguas sobre la clasificación de errores, la confirmación de arranque, el bloqueo de comprobación y el formato del título. Se adaptaron las regresiones y la repetición pasó. La evidencia separa paquetes reales y fixtures de laboratorio. La regla temporal de Polkit permitió probar el instalador desde GTK en la sesión Wayland sin consola física. La aprobación con el diálogo interactivo de escritorio todavía requiere una sesión normal de Link28.

### Causa de la saturación gráfica

El código anterior devolvía a `GLib.idle_add` el resultado de `Gtk.Widget.grab_focus()`. GTK devuelve verdadero si el foco ya está colocado, por lo que GLib volvía a despachar el callback. La regresión de GTK confirmó que el nuevo callback lo retira explícitamente. La VM registró un tick de CPU sobre seis segundos con Configuración visible, con 100 ticks por segundo y 232 700 KiB de RSS. Es una medición breve en Wayland virtual. El PID histórico de Link28 ya no existía y no se pudo inspeccionar su pila. [Gtk.Widget.grab_focus](https://docs.gtk.org/gtk4/method.Widget.grab_focus.html) · [GLib.idle_add](https://docs.gtk.org/glib/func.idle_add.html).

### Pendientes de aceptación

Falta pulsar físicamente Ctrl + Espacio y validar la autenticación interactiva real de Polkit en la sesión normal de Link28. La prueba de regresión de este rediseño cubrió búsquedas locales y el bloqueo de una operación de indexación. El montaje SMB/GVfs real corresponde a la evidencia anterior de 0.8.12. Quedan por ejecutar pruebas prolongadas del residente, una pérdida brusca de energía durante la instalación y casos de disco físicamente lleno en la VM. La clasificación de falta de espacio y tiempo agotado sí pasó en la suite.

## Evidencia anterior de 0.8.12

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

## Preparación de TEST2

La rama local `desarrollo/0.8.13-test2` incorpora un aviso en Configuración → Actualizaciones con el texto «0.8.13 TEST2 · Prueba de actualización manual». El título también muestra `0.8.13 TEST2`. Dos compilaciones generaron el mismo paquete con SHA‑256 `096047995c2947decddc99d6f970d4075c1b2f01d58ba1c81c1899e6256615f3`. Las notas se generaron desde `CHANGELOG.md`.

El archivo de laboratorio conserva TEST1 y TEST2 en `testing`. Se verificaron las firmas y los hashes. El cliente de TEST1 seleccionó y descargó TEST2 a través de HTTPS con la confianza TLS limitada a la comprobación aislada. La suite `stable` del archivo de laboratorio quedó vacía. El archivo sirve para validar TEST2 y conservar la reversión a TEST1.

El DEB definitivo de TEST2 se instaló además en una VM con GNOME/Wayland mediante la ventana de actualización manual de TEST1 y con el temporizador inactivo. Se verificó el título, el nuevo aviso visible y la conservación de SQLite y configuración. Los registros están en `dist/evidencia-test2-vm.txt`.
