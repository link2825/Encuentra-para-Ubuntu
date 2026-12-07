# Actualizaciones de Encuentra

TEST1 incorpora la sección **Configuración → Actualizaciones** en Ubuntu 26.04. Usa APT para autenticar e instalar y un temporizador de systemd dedicado a Encuentra. Ubuntu conserva sus propios temporizadores, fuentes y políticas.

| Preferencia | Valor inicial | Alcance |
| --- | --- | --- |
| Buscar automáticamente | Activado | Equipo |
| Instalar automáticamente | Activado | Equipo |
| Mostrar notificaciones | Activado | Usuario |
| Frecuencia | 24 horas | Equipo |
| Canal | Estable | Equipo |

Los cambios del equipo y las acciones manuales requieren autenticación de administrador con Polkit. La frecuencia se cuenta desde la última comprobación. El temporizador evalúa cada minuto si toca consultar o reintentar una instalación pendiente. **Buscar actualizaciones** solicita una comprobación fuera del horario y **Actualizar ahora** confirma la versión candidata. La actualización se instala una vez que se cierran todas las instancias de Encuentra y terminan sus procesos de indexación. Una ventana oculta o una instancia iniciada con `--background` sigue siendo una instancia activa. Puedes usar **Salir de Encuentra** en la sección de actualizaciones para liberar la aplicación sin detener el indexador.

La comprobación se ejecuta en segundo plano. El notificador se inicia al entrar a GNOME y usa el servicio de escritorio de la sesión. Registra en el perfil del usuario la última versión notificada y el incidente activo. Si acabas de instalar el paquete en una sesión ya iniciada, el notificador entra en funcionamiento en el siguiente inicio de sesión.

## Instalación de TEST1

Usa una VM o equipo de pruebas con Ubuntu 26.04. Cierra Encuentra y espera a que termine la indexación antes de instalar manualmente. Ejecuta desde la raíz del código fuente después de compilar.

```bash
./build-deb.sh
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  cd dist
  sha256sum --check SHA256SUMS
  sudo apt install ./encuentra_0.8.12-test1_all.deb
  dpkg-query -W -f='${Version}\n' encuentra
)
```

El paquete no incluye una fuente activa ni una clave de producción. Configuración muestra «Repositorio de actualizaciones sin configurar» hasta que el administrador aprovisione una fuente firmada. El paquete reemplaza la instalación histórica `busca-ai` mediante `Conflicts` y `Replaces` para evitar los dos lanzadores. Se mantiene la identidad de escritorio `local.encuentra.Gtk4` y los scripts de paquete no trabajan sobre `~/.local/share/busca-ai/`. [Política de relaciones entre paquetes de Debian](https://www.debian.org/doc/debian-policy/ch-relationships.html).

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

## Recuperación de TEST4

1. Conserva el paquete original y verifica su SHA‑256 con el valor del informe de continuidad. Cierra Encuentra, espera al indexador y conserva una copia coherente del índice y la configuración.
2. Si activaste el temporizador, detenlo y deshabilítalo con `sudo systemctl disable --now encuentra-update.timer`. Espera a que concluya cualquier operación de APT o Encuentra antes de continuar. Consulta `sudo journalctl -u encuentra-update.service` ante un error.
3. Desde el directorio del paquete original, reinstala la versión seleccionada.

```bash
(
  set -e
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  trap 'printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  sha256sum encuentra_0.8.11-test4_all.deb
  sudo apt install --allow-downgrades ./encuentra_0.8.11-test4_all.deb
  dpkg-query -W -f='${Version}\n' encuentra
)
```

El parámetro de descenso solo se aplica a la recuperación manual. Si dpkg dejó una transacción incompleta, revisa `sudo dpkg --audit` antes de reintentar la instalación. Conserva los datos actuales salvo que una comprobación confirme que requieren restauración. Para retirar Encuentra, APT elimina las unidades, la política Polkit, el notificador y el lanzador. La purga también quita el estado del actualizador. El archivo de bloqueo efímero de `/run` se limpia al reiniciar. La configuración y el anillo APT aprovisionados por un administrador se gestionan por separado.
