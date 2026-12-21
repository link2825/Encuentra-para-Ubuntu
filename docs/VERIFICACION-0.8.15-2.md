# Verificación de Encuentra 0.8.15-2

La clave de producción de Encuentra tiene la huella primaria
`9F737F1658DC70B6C483BBFAF3BDB122DBFA41EC`. Antes de confiar en el anillo,
compara la huella por un canal de confianza.

Descarga el [DEB y SHA256SUMS de v0.8.15-2](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.15-2).
El siguiente procedimiento comprueba la firma de `InRelease`, obtiene
del manifiesto firmado el SHA-256 de `Packages.gz` y compara el DEB
descargado con el hash registrado para 0.8.15-2 en el índice autenticado.

# Verify Encuentra 0.8.15-2

The primary fingerprint of the production key is
`9F737F1658DC70B6C483BBFAF3BDB122DBFA41EC`. Compare it through a trusted
channel before trusting the keyring.

Download the [DEB and SHA256SUMS for v0.8.15-2](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.15-2).
The commands below verify the `InRelease` signature, use its SHA-256
manifest to authenticate `Packages.gz`, and check the local DEB against
the authenticated hash for 0.8.15-2.

```bash
(
  set -eu
  printf '%s\n' '========== INICIO DEL RESULTADO =========='
  tmp=$(mktemp -d)
  trap 'rm -r "$tmp"; printf "%s\n" "========== FIN DEL RESULTADO =========="' EXIT
  base=https://link2825.github.io/Encuentra-para-Ubuntu
  curl -fsS "$base/encuentra-archive-keyring.gpg" -o "$tmp/key.gpg"
  fp=$(gpg --batch --show-keys --with-colons "$tmp/key.gpg" |
    awk -F: '$1=="pub" {primary=1; next} $1=="fpr" && primary {print $10; primary=0}')
  test "$fp" = 9F737F1658DC70B6C483BBFAF3BDB122DBFA41EC
  curl -fsS "$base/dists/stable/InRelease" -o "$tmp/InRelease"
  gpgv --keyring "$tmp/key.gpg" --output "$tmp/Release" "$tmp/InRelease"
  curl -fsS "$base/dists/stable/main/binary-all/Packages.gz" -o "$tmp/Packages.gz"
  hash=$(awk '$0=="SHA256:" {section=1; next}
    section && /^[[:space:]]/ && $3=="main/binary-all/Packages.gz" {print $1}
    section && !/^[[:space:]]/ {exit}' "$tmp/Release")
  test "${#hash}" -eq 64
  printf '%s  %s\n' "$hash" "$tmp/Packages.gz" | sha256sum --check
  gzip -dc "$tmp/Packages.gz" > "$tmp/Packages"
  hash=$(awk -v RS='' -v FS='\n' '/(^|\n)Package: encuentra(\n|$)/ &&
    /(^|\n)Version: 0[.]8[.]15-2(\n|$)/ {
    for (i=1; i<=NF; i++) if ($i ~ /^SHA256: /) print substr($i,9)
  }' "$tmp/Packages")
  test "${#hash}" -eq 64
  printf '%s  %s\n' "$hash" 'encuentra_0.8.15-2_all.deb' | sha256sum --check
  sha256sum --check SHA256SUMS
)
```

[Autenticación de APT en Ubuntu / Ubuntu APT archive authentication](https://manpages.ubuntu.com/manpages/resolute/man8/apt-secure.8.html)
