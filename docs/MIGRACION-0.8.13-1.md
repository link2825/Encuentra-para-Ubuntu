# Migración de Link28 a Encuentra 0.8.13-1

Este procedimiento se aplica después de autorizar la publicación. Link28 parte de `0.8.13~test3`, con el canal TLS local de pruebas y una política de 24 horas.

## Preparar la publicación

1. Revisa el DEB y las notas definitivas. La etiqueta preparada es `v0.8.13` y el artefacto es `encuentra_0.8.13-1_all.deb`. Adjunta el DEB y su `SHA256SUMS` al Release antes de activar el manifiesto de retención que los referencia.
2. Tras autorizar la publicación, ejecuta el flujo **Encuentra APT** con la publicación y el canal estable habilitados. Verifica en Pages la firma de `InRelease`, el índice estable y que la versión, tamaño y SHA-256 de 0.8.13-1 coincidan con el artefacto aprobado. El canal estable también conserva 0.8.12-1 para recuperación de equipos que partan de esa versión.
3. Conserva los DEB de TEST3 y 0.8.13-1, el respaldo raíz de la sesión de pruebas, la configuración anterior y la base SQLite de Link28. Usa la API de copia de SQLite y comprueba `PRAGMA quick_check`. Conserva el catálogo local de pruebas hasta comprobar el arranque de estable.

## Comprobación previa al cambio de canal

El anillo público debe contener exactamente la clave primaria de Encuentra cuya huella es `9F737F1658DC70B6C483BBFAF3BDB122DBFA41EC`. La consulta usa únicamente archivos temporales y el APT de TEST3. No modifica el origen activo de Link28.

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
  /usr/bin/python3 - "$trabajo" "$origen" <<'PY'
import apt_pkg, subprocess, sys
from pathlib import Path
import runpy

apt_pkg.init()
work = Path(sys.argv[1])
helper = runpy.run_path('/usr/lib/encuentra/encuentra-update')
installed = subprocess.check_output(
    ['dpkg-query', '-W', '-f=${Version}', 'encuentra'], text=True)
assert installed == '0.8.13~test3', installed
apt_dir = work / 'apt'
apt_dir.mkdir()
options = helper['apt_options'](apt_dir, sys.argv[2], 'stable', work / 'encuentra.gpg')
_, candidate = helper['inspect'](options, installed, 'stable')
assert candidate and candidate['version'] == '0.8.13-1', candidate
assert candidate['sha256'] == '1f4e230349899f8d3ef642547883b4cb86a9356fd110b2af5a11bbd9d56ddeb2'
assert candidate['size'] == 411398 and candidate['notes']
print(candidate['version'], candidate['sha256'], candidate['size'])
PY
)
```

## Aplicación y verificación tras la autorización

1. Guarda copias de `/etc/encuentra/updates.json`, `/usr/share/keyrings/encuentra-archive-keyring.gpg`, `/var/lib/encuentra-updates/policy.json` y `status.json`. Anota el estado del temporizador, el residente y la versión con `dpkg-query`. Esos cuatro archivos son específicos del canal y del equipo.
2. Pausa `encuentra-update.timer` y espera que `encuentra-update.service` quede inactivo. Con los respaldos listos, instala el anillo público y escribe la fuente estable siguiendo la configuración de [Activar actualizaciones desde GitHub](ACTUALIZACIONES.md#activar-actualizaciones-desde-github). Aplaza el paso que inicia el temporizador hasta terminar la comprobación de Configuración. Antes de iniciarlo, confirma en Configuración el origen y las preferencias, y elige el modo manual o automático. Para el modo automático conserva la política `on on 24`. Registra la versión que ejecuta el residente tras la instalación. Puede conservar el PID gracias a `execv`.
3. Comprueba `dpkg --audit`, el estado `complete`, el aviso de GNOME, el recibo de ejecución y la política de 24 horas sin drop-ins de laboratorio. Compara la configuración y la integridad de SQLite con su copia. Apaga el servidor TLS local de pruebas solo tras confirmar la migración y conservar su respaldo privado.
4. Si la precomprobación o la actualización no termina correctamente, conserva los registros y detén el temporizador mientras investigas. Restaura de los respaldos el anillo, el origen y la política de TEST3 si necesitas volver al canal local. Una fuente estable no incluye el DEB de TEST3. Si la instalación desde TEST3 ya modificó el paquete, usa el DEB TEST3 autenticado que guardaste y verifica su hash antes de recuperar. Si dpkg quedó interrumpido, consulta primero `dpkg --audit` y trabaja solo sobre Encuentra.

[Autenticación APT en Ubuntu](https://manpages.ubuntu.com/manpages/resolute/man8/apt-secure.8.html)
