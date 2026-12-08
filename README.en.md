# Encuentra for Ubuntu

[Español](README.md) · **English**

Encuentra is a desktop search tool for Ubuntu. Use one search bar to open installed applications and find **files and folders** on your computer, on a **NAS over SMB/GVfs**, or on an existing **rclone mount**. Its SQLite index stores names, paths, and modification times.

**Stable release 0.8.13-1** · Ubuntu 26.04 · GTK 4 and libadwaita

[Download DEB](https://github.com/link2825/Encuentra-para-Ubuntu/releases/download/v0.8.13/encuentra_0.8.13-1_all.deb) · [SHA-256](https://github.com/link2825/Encuentra-para-Ubuntu/releases/download/v0.8.13/SHA256SUMS) · [Release notes](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.13) · [Signed APT repository](https://link2825.github.io/Encuentra-para-Ubuntu/)

[![0.8.13-1 DEB downloads on GitHub Releases](https://img.shields.io/github/downloads/link2825/Encuentra-para-Ubuntu/v0.8.13/encuentra_0.8.13-1_all.deb?label=DEB%20downloads)](https://github.com/link2825/Encuentra-para-Ubuntu/releases/tag/v0.8.13)

![Encuentra search bar on Ubuntu](docs/capturas/01-encuentra.png)

## What you can search

| Source | How to use it |
| --- | --- |
| Local files and folders | Add the locations you want to index in Settings. |
| Installed applications | Search by name to find and open an application. |
| NAS and SMB shares | Connect the SMB share in your Ubuntu session and add it in Settings. |
| rclone mounts | Add the mount point as an indexed folder and keep it available when indexing or opening files. |

Open Encuentra from the applications menu or assign a keyboard shortcut in Settings. Use **Update index** after adding a location. [User manual in Spanish](docs/MANUAL.md)

## Install and update

Download the DEB and `SHA256SUMS` to the same directory, then run:

```bash
(
  set -e
  printf '%s\n' '========== BEGIN RESULT =========='
  trap 'printf "%s\n" "========== END RESULT =========="' EXIT
  sha256sum --check SHA256SUMS
  sudo apt install ./encuentra_0.8.13-1_all.deb
)
```

Use the authenticity guide to check the package against the signed index. Once the [stable source](docs/ACTUALIZACIONES.md#activar-actualizaciones-desde-github) is configured, you can read the release notes in Settings and install updates manually or let systemd install them when automatic installation is enabled. The default check interval is 24 hours. [Authenticity verification](docs/VERIFICACION-0.8.13.md)

## Screenshots

| Files and folders | Documents |
| --- | --- |
| ![Search results by file name](docs/capturas/02-encuentra.png) | ![Document search results](docs/capturas/03-encuentra.png) |

![Encuentra in the GNOME application launcher](docs/capturas/04-encuentra.png)

## Performance over time

![CPU, RSS, and PSS medians with Settings open](docs/rendimiento-0.8.13.svg)

With **Settings open** under equivalent conditions on Link28, median CPU usage fell from **99.91% to 0.08% of one core** between 0.8.12-1 and 0.8.13-1. All three versions used the same virtual desktop session and a test profile with no indexed locations. Each version was measured three times. Memory usage stayed in a similar range. [Method and preliminary measurements in Spanish](docs/RENDIMIENTO.md) · [CSV data](docs/rendimiento-0.8.13.csv)

## Known issue and recovery

If there is insufficient space to download an update, Encuentra may show a generic download error. APT stops the operation and records the cause in the updater journal. A more specific message is planned for a later version.

Settings and the index are stored in `~/.local/share/busca-ai/`. Keep that directory during updates and recovery. [Previous releases](https://github.com/link2825/Encuentra-para-Ubuntu/releases) · [Recovery guide in Spanish](docs/ACTUALIZACIONES.md#recuperación-de-test1) · [0.8.13-1 test results in Spanish](docs/PRUEBAS-ACTUALIZACIONES.md#0813-1-estable)

## Build

Run `./build-deb.sh` to rebuild the package. The installed source and Debian metadata are in `packaging/`.
