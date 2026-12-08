# Continuidad de Encuentra 0.8.12 estable

La rama `desarrollo/0.8.12-estable` promueve la entrega aprobada de TEST1, que se conserva en `recuperacion/0.8.12-test1` y en el commit `870c7f1`. La rama TEST1 parte de `origin/main` en `14b6b42`. El commit `b2df684` recupera TEST4 sobre el historial oficial. Las referencias `recuperacion/test4` y `recuperacion-0.8.11-test4` conservan la extracción anterior.

| Elemento | SHA‑256 |
| --- | --- |
| `encuentra_0.8.12-1_all.deb` | `a91f5ba4d39d672a80bba33d0d68942999c9a3ad6b0b9d34dccbbeb1d2fe5d9c` |
| `encuentra_0.8.12-test1_all.deb` de recuperación | `fb0c5797a35b287f09591da40db504e675f03aedf3016f146968a0c340b923c9` |
| `encuentra_0.8.11-test4_all.deb` de recuperación | `384e6996daeaea966c9a8353e1fb3c1cb2160a54499472967503c68e07272f6f` |
| `gui_gtk4.py` de TEST4 original | `e41899da1b05fb54239765aab8d0e40e77dd1189cea5f1593bf94a3cd62f2246` |

Antes de editar, el equipo principal tenía instalado `0.8.12~test1`. La copia de SQLite se obtuvo con la API de respaldo en modo de lectura y pasó `PRAGMA quick_check`. La configuración se comparó byte por byte y ambos archivos conservaron propietario, grupo y modo. El respaldo de datos y el DEB original están en un directorio privado bajo `~/.local/share/encuentra-recuperacion/`, fuera de Git. La configuración y la base de datos de la VM fueron generadas para el laboratorio.

El siguiente paso requiere autorización para aplicar los cambios de laboratorio en Link28. El [Release `v0.8.12`](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.12) está publicado con su DEB y SHA‑256. El artefacto histórico `v0.8.10-2` permanece en el manifiesto de retención con la suma de su Release. La activación del repositorio APT exige desplegar y verificar los metadatos firmados en GitHub Pages.

Consulta el [procedimiento de laboratorio y reversión](ACTUALIZACIONES.md), la [seguridad de publicación](SEGURIDAD-ACTUALIZACIONES.md) y las [pruebas](PRUEBAS-ACTUALIZACIONES.md).


## Rediseño 0.8.13 TEST1

La rama local `desarrollo/0.8.13-test1` y la referencia de recuperación `recuperacion/pre-0.8.13` parten de `09e3523`, después de la publicación de 0.8.12. Antes de editar se copiaron el DEB estable, TEST1 de 0.8.12 y los datos de Link28 en un directorio privado de recuperación. SQLite pasó `quick_check` y se comparó la configuración.

El equipo principal seguía en `0.8.12~test1`. El PID histórico ya no estaba presente y la lectura de los atajos de Encuentra encontró solo la entrada vigente. La rama de pruebas y las llaves de laboratorio permanecen fuera del repositorio de producción. La validación en Link28 y cualquier publicación requieren autorización posterior.
