# Encuentra para Ubuntu · Canal APT de pruebas

Origen HTTPS: `https://raw.githubusercontent.com/link2825/Encuentra-para-Ubuntu/apt-testing`. Suite: `testing`. Componente: `main`.

La rama contiene TEST5 y conserva el DEB exacto de TEST4-4 para recuperación manual. Limita la confianza de APT al anillo público de pruebas mediante `Signed-By`.

- Huella de la [clave pública](encuentra-archive-keyring.gpg): `EB3BAABD5970DD2B962100E57D9AEAFF0CC85F24`.
- Metadatos APT válidos hasta: Mon, 28 Dec 2026 04:07:09 +0000.
- Configuración de referencia para un entorno de pruebas de Encuentra: [encuentra-testing.json](encuentra-testing.json).
- Lanzamiento y notas de TEST5: [GitHub Releases](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.14-test5).

TEST4-4 puede actualizar a TEST5. Su actualizador omite su propia revisión del catálogo de recuperación automática. Conserva el DEB anterior y su SHA-256 antes del primer salto. Los metadatos deben renovarse con la clave de este canal antes de la fecha indicada.
