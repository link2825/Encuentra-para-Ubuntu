# Actualizaciones de Encuentra

Encuentra incorpora la sección **Configuración → Actualizaciones** en Ubuntu 26.04. Usa APT para autenticar e instalar y un temporizador de systemd dedicado a Encuentra. Ubuntu conserva sus propios temporizadores, fuentes y políticas.

| Preferencia | Valor inicial | Alcance |
| --- | --- | --- |
| Buscar automáticamente | Activado | Equipo |
| Instalar automáticamente | Activado | Equipo |
| Mostrar notificaciones | Activado | Usuario |
| Frecuencia | 24 horas | Equipo |
| Canal | Estable | Equipo |

Los cambios del equipo y las acciones manuales requieren autenticación de administrador con Polkit. La frecuencia se cuenta desde la última comprobación. El temporizador evalúa cada minuto si toca consultar o reintentar una instalación pendiente. **Buscar actualizaciones** solicita una comprobación fuera del horario y **Actualizar ahora** confirma la versión candidata. En TEST1, cualquier instancia residente conserva el bloqueo durante toda su vida. Para la primera migración usa **Salir de Encuentra** cuando se detecte la actualización y el indexador haya terminado. El temporizador reintenta la instalación pendiente. En 0.8.12 estable el residente sale de forma cooperativa cuando sus ventanas están ocultas y no quedan búsquedas ni trabajos en curso. El indexador conserva su propio bloqueo. Tras concluir la operación, el residente vuelve a iniciarse en segundo plano con los archivos instalados. El identificador de aplicación de GTK conserva una sola instancia activa por sesión.

La comprobación se ejecuta en segundo plano. El notificador se inicia al entrar a GNOME y usa el servicio de escritorio de la sesión. Registra en el perfil del usuario la última versión notificada y el incidente activo. Si acabas de instalar el paquete en una sesión ya iniciada, el notificador entra en funcionamiento en el siguiente inicio de sesión.

## Instalación inicial en una máquina de pruebas

Usa una VM o equipo de pruebas con Ubuntu 26.04. Cierra Encuentra y espera a que termine la indexación antes de instalar manualmente. Ejecuta desde la raíz del código fuente después de compilar.

```bash
./build-deb.sh
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  cd dist
  sha256sum --check SHA256SUMS
  sudo apt install ./encuentra_0.8.12-1_all.deb
  dpkg-query -W -f='${Version}\n' encuentra
)
```

Para validar la migración automática en Link28, conserva TEST1 y usa el procedimiento de laboratorio de abajo. El paquete no incluye una fuente activa ni una clave de producción. Configuración muestra «Repositorio de actualizaciones sin configurar» hasta que el administrador aprovisione una fuente firmada. El paquete reemplaza la instalación histórica `busca-ai` mediante `Conflicts` y `Replaces` para evitar los dos lanzadores. Se mantiene la identidad de escritorio `local.encuentra.Gtk4` y los scripts de paquete no trabajan sobre `~/.local/share/busca-ai/`. [Política de relaciones entre paquetes de Debian](https://www.debian.org/doc/debian-policy/ch-relationships.html).

## Activar actualizaciones desde GitHub

Con Encuentra instalado, configura una vez el origen estable. El comando comprueba la huella de la clave, verifica la firma del repositorio y activa el temporizador de Encuentra.

```bash
(
  set -eu
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trabajo=$(mktemp -d)
  trap 'rm -r "$trabajo"; printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  origen=https://link2825.github.io/Encuentra-para-Ubuntu
  curl -fsS "$origen/encuentra-archive-keyring.gpg" -o "$trabajo/encuentra.gpg"
  huella=$(gpg --batch --show-keys --with-colons "$trabajo/encuentra.gpg" |
    awk -F: '$1=="pub" {primaria=1; next} $1=="fpr" && primaria {print $10; primaria=0}')
  test "$huella" = 9F737F1658DC70B6C483BBFAF3BDB122DBFA41EC
  curl -fsS "$origen/dists/stable/InRelease" -o "$trabajo/InRelease"
  gpgv --keyring "$trabajo/encuentra.gpg" "$trabajo/InRelease"
  sudo install -d -m 755 /etc/encuentra
  sudo install -m 644 "$trabajo/encuentra.gpg" /usr/share/keyrings/encuentra-archive-keyring.gpg
  printf '{"uri":"%s","channel":"stable"}\n' "$origen" | sudo tee /etc/encuentra/updates.json >/dev/null
  sudo systemctl enable --now encuentra-update.timer
  systemctl list-timers encuentra-update.timer
)
```

## Activación autorizada de una fuente firmada

1. Verifica el repositorio y la huella de su clave dedicada por un canal de confianza independiente. Guarda el anillo público binario en `/usr/share/keyrings/encuentra-archive-keyring.gpg` con propietario `root:root` y modo `0644`.
2. Crea `/etc/encuentra/updates.json` con propietario `root:root` y modo `0644`. El objeto contiene `uri`, la URL HTTPS verificada de la raíz APT, y `channel`, con valor `stable` o `testing`. Si se omite `channel`, se usa `stable`.
3. En la máquina autorizada, busca actualizaciones desde Configuración para comprobar la fuente. Activa el temporizador cuando hayas confirmado la firma y el canal.

```bash
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  sudo systemctl enable --now encuentra-update.timer
  systemctl list-timers encuentra-update.timer
)
```

El archivo de preferencias del equipo está en `/var/lib/encuentra-updates/policy.json`. El estado y las fechas se conservan en `/var/lib/encuentra-updates/status.json`. Las preferencias y el historial de notificación pertenecen al usuario y usan `$XDG_STATE_HOME/encuentra` o `~/.local/state/encuentra`.

## Prueba temporal en Link28 con autorización previa

Usa el repositorio firmado de laboratorio publicado en bucle local. Su URL en Link28 es `https://127.0.0.1:42213`. La prueba requerirá renovar la clave y el certificado efímeros si vencen. En una VM QEMU con red de usuario, el host se alcanza como `10.0.2.2`. Consulta las [pruebas del laboratorio](PRUEBAS-ACTUALIZACIONES.md).

Archivos y cambios exactos propuestos para Link28:

| Ubicación | Contenido o acción |
| --- | --- |
| `/etc/encuentra/updates.json` | `{"uri":"https://127.0.0.1:42213","channel":"stable"}` |
| `/usr/share/keyrings/encuentra-archive-keyring.gpg` | Anillo público del laboratorio. Verifica su huella antes de instalarlo. APT lo restringe con `Signed-By`. |
| `/etc/encuentra/laboratorio-ca-bundle.crt` | Copia del conjunto de certificados del sistema con el certificado TLS de laboratorio añadido. El servicio dedicado monta el archivo en su propio espacio de nombres. |
| `/run/systemd/system/encuentra-update.service.d/90-laboratorio.conf` | `[Service]` y `BindReadOnlyPaths=/etc/encuentra/laboratorio-ca-bundle.crt:/etc/ssl/certs/ca-certificates.crt`. |
| `/run/systemd/system/encuentra-update.timer.d/90-laboratorio.conf` | `[Timer]` con `OnCalendar=`, `OnActiveSec=1s`, `OnUnitInactiveSec=60s` y `AccuracySec=1s`. |
| systemd | `systemctl daemon-reload`, seguido de `systemctl start encuentra-update.timer`. No se habilita un arranque persistente. |

Antes de aplicar, comprueba que los archivos de destino siguen ausentes o respalda sus valores anteriores. Verifica la configuración TLS y la firma del origen y deja que el temporizador inicie el servicio. El intervalo de 60 segundos corresponde a la activación de la unidad y a los reintentos de una actualización pendiente. La primera comprobación vence inmediatamente cuando TEST1 carece de una comprobación previa. La preferencia de 24 horas queda intacta. [Temporizadores de systemd 259](https://freedesktop.org/software/systemd/man/259/systemd.timer.html) · [Autenticación de repositorios APT](https://manpages.debian.org/unstable/apt/apt-secure.8.en.html).

Cuando TEST1 avise de la nueva versión, espera a que termine la indexación y usa **Salir de Encuentra**. Confirma por el diario y Configuración que el temporizador instaló `0.8.12-1`. Vuelve a abrir Encuentra o ejecuta `/usr/bin/encuentra --background` en tu sesión. Para cerrar la prueba, detén el temporizador de Encuentra, retira solo los dos archivos `90-laboratorio.conf` y los archivos de fuente, clave y certificado de laboratorio, ejecuta `systemctl daemon-reload` y detén el servidor HTTPS local. Si existía una configuración anterior, restáurala y restablece el estado original del temporizador. La preferencia de comprobación seguirá en 24 horas.

## Recuperación de TEST1

1. Conserva el paquete original y verifica su SHA‑256 con el valor del informe de continuidad. Cierra Encuentra, espera al indexador y conserva una copia coherente del índice y la configuración.
2. Si activaste el temporizador, detenlo y deshabilítalo con `sudo systemctl disable --now encuentra-update.timer`. Espera a que concluya cualquier operación de APT o Encuentra antes de continuar. Consulta `sudo journalctl -u encuentra-update.service` ante un error.
3. Desde el directorio del paquete original, reinstala la versión seleccionada.

```bash
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  printf '%s  %s\n' fb0c5797a35b287f09591da40db504e675f03aedf3016f146968a0c340b923c9 \
    encuentra_0.8.12-test1_all.deb | sha256sum --check
  sudo apt install --allow-downgrades ./encuentra_0.8.12-test1_all.deb
  dpkg-query -W -f='${Version}\n' encuentra
)
```

El parámetro de descenso solo se aplica a la recuperación manual. Si dpkg dejó una transacción incompleta, revisa `sudo dpkg --audit` antes de reintentar la instalación. Conserva los datos actuales salvo que una comprobación confirme que requieren restauración. Para retirar Encuentra, APT elimina las unidades, la política Polkit, el notificador y el lanzador. La purga también quita el estado del actualizador. El archivo de bloqueo efímero de `/run` se limpia al reiniciar. La configuración y el anillo APT aprovisionados por un administrador se gestionan por separado.
