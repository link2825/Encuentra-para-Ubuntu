# Evolución del rendimiento

## Mediciones preliminares de Link28

| Versión | Escenario registrado | CPU de un núcleo | RSS | PSS |
| --- | --- | ---: | ---: | ---: |
| 0.8.12~test1 | Residente durante la inspección previa a TEST1 de 0.8.13 | 99,9 % | 729 MiB | — |
| 0.8.13~test1 | Residente, muestra de 6 s | 1,17 % | 413 MiB | 266 MiB |
| 0.8.13~test3 | Residente en segundo plano, muestra de 15 s | 0,07 % | 74,60 MiB | 33,61 MiB |

Estas muestras proceden de sesiones distintas, con cargas, ventanas y tiempos de observación diferentes. Sirven para documentar la observación inicial. La gráfica del README usa la serie controlada de abajo.

## Protocolo comparable

- Link28, Ubuntu 26.04.1, GTK 4, Xvfb a 1280 × 800 × 24 y renderizador Cairo. Se usaron los DEB de 0.8.12-1, 0.8.13~test3 y 0.8.13-1 extraídos sin instalarlos.
- Las tres versiones abrieron Configuración. Cada ejecución tuvo directorios XDG temporales, GSettings en memoria, el mismo perfil de prueba sin carpetas indexadas y el origen APT desactivado para la medición.
- Tres rondas en el mismo orden de versiones, con arranque independiente. Cada muestra comienza después de cuatro segundos de calentamiento y dura doce segundos. El CSV conserva las muestras individuales.
- CPU es la diferencia de tiempo de usuario y sistema en `/proc/PID/stat`, expresada como porcentaje de un núcleo. RSS y PSS se leen de `smaps_rollup` al terminar cada muestra. Un resultado de 0,00 % indica que el contador de CPU no avanzó durante ese intervalo.
- La gráfica muestra medianas con escala independiente por métrica. La memoria corresponde al proceso de Encuentra. El protocolo no representa búsquedas, indexación activa, SMB ni una sesión Wayland con datos reales. [Documentación de procfs](https://www.kernel.org/doc/html/latest/filesystems/proc.html).

### Medianas de la comparación

| Versión | CPU de un núcleo | RSS | PSS |
| --- | ---: | ---: | ---: |
| 0.8.12-1 | 99,91 % | 190,77 MiB | 80,04 MiB |
| 0.8.13~test3 | 0,08 % | 192,28 MiB | 80,90 MiB |
| 0.8.13-1 | 0,08 % | 192,19 MiB | 80,69 MiB |

En esta prueba, la mejora observable está en el consumo de CPU con Configuración visible. La memoria quedó en un rango parecido para las tres versiones.

## Generación en versiones futuras

Ejecuta el medidor con los DEB que quieras comparar y conserva el CSV junto a la gráfica. Usa una sesión D-Bus y Xvfb aislada con las dependencias GTK del paquete y Python 3. El generador SVG usa solo la biblioteca estándar de Python.

```bash
(
  set -eu
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  runtime=$(mktemp -d)
  trap 'rm -r "$runtime"; printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  export XDG_RUNTIME_DIR="$runtime"
  dbus-run-session -- xvfb-run -a -s '-screen 0 1280x800x24' \
    scripts/medir-rendimiento --salida docs/rendimiento-0.8.13.csv \
    /ruta/al/deb-anterior /ruta/al/deb-de-prueba /ruta/al/deb-estable
  scripts/generar-grafica-rendimiento docs/rendimiento-0.8.13.csv docs/rendimiento-0.8.13.svg
)
```

Para comparar futuras versiones con estas cifras, incluye el DEB de referencia en cada ronda bajo el mismo protocolo. Registra cambios de hardware, sistema operativo, ventanas o datos antes de comparar series.
