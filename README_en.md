# ScopePower

*[Leer en español](README.md)*

Telescope control and real-time photo stacking from your phone. A mini PC next to the mount runs
a web server (Flask) and talks to the mount and the camera through ASCOM or the manufacturer's
native SDK; from a phone or tablet on the same Wi-Fi you point, focus, stack and process without
touching the PC.

A personal project, tested in the field with a Sky-Watcher AZ GoTo mount, an Evoguide 50 and a
Player One Saturn-C camera. The app speaks **English and Spanish** (screens and PC voice); the
code, comments and commit messages are in Spanish.

![Lagoon Nebula: 30 frames of 20 s stacked live and processed in ScopePower](docs/capturas/resultado-lagoon.webp)

| Live stacking | Night plan |
|---|---|
| ![Live stacking](docs/capturas/apilado-en-vivo.webp) | ![Night plan](docs/capturas/plan-de-la-noche.webp) |
| **Gallery editor** | **Focusing with a Bahtinov mask** |
| ![Editor](docs/capturas/editor-galeria.webp) | ![Focus](docs/capturas/camara-enfoque-bahtinov.webp) |
| **Daytime camera: the Sun** | **Stacking statistics and options** |
| ![Day mode](docs/capturas/camara-modo-dia-sol.webp) | ![Statistics](docs/capturas/apilado-estadisticas.webp) |
| **Tonight: what to observe today** | **Night plan schedule** |
| ![Tonight](docs/capturas/esta-noche.webp) | ![Night plan schedule](docs/capturas/plan-cronograma.webp) |
| **Annotated Moon** | **Sunspots: groups and size** |
| ![Annotated Moon](docs/capturas/luna-anotada.webp) | ![Sunspots](docs/capturas/sol-grupos.webp) |

The screenshots show the Spanish interface. More in [docs/capturas](docs/capturas).

## What it does

- **“What do you want to do today?” guide**: the main button on the home screen walks you step by step,
  with a traffic light for each check, through deep sky (also mosaics and several objects in one night), the
  Sun, the Moon, landscapes, focusing and calibration frames, until everything is one tap away from “Start”.
- **GoTo by name or by voice** (“go to M31”), with a local catalog (OpenNGC, HYG, own aliases) and
  automatic plate-solving centering with ASTAP after every GoTo.
- **Live stacking**: each frame is aligned and added while capturing, rejecting bad frames, with
  library darks and flats, plane and satellite trail detection and multiscale stretching.
- **Gallery and editor**: processing, crop, rotation and mirror, deconvolution, color calibration
  from the stars, annotations of NGC/IC objects and of the Moon's seas and craters, and comet
  compositing; colour and point curves are adjusted instantly on your own device, even while the
  mini PC is stacking. The processed photo can also be downloaded as a 16-bit TIFF to retouch it
  in Photoshop or another program.
- **Offline planetarium** (Celestia Atlas engine) showing the telescope position and the camera
  framing; every object with its true-size outline and whether it fits the field or needs a mosaic, and
  the “Real sky” (DSS photos the PC keeps for the field). “Tonight” suggests what to observe and the
  **night plan** chains objects on its own; **Telescopius** lists (through its API or the exported CSV)
  enter the plan with their framing. Several named plans are kept, and you pick which one to run.
- **Special modes**: tiled mosaics, stacking on the comet nucleus, tracking of moving objects with
  video, daytime imaging and guiding on the disk of the Sun or the Moon, timelapse.
- **Camera**: test shot, live mode, assisted focusing (Bahtinov and daytime), darks and flats, a
  calibration library by exposure, gain, binning and sensor temperature.
- **Mount**: speed pad, multi-point alignment, altitude limits, parking, a sidereal tracking
  watchdog, direct UDP access to the SynScan Wi-Fi module as well as ASCOM.
- **Voice announcements** on the PC, IP announcement at startup,
  low disk space warning and its own Wi-Fi hotspot for the field.
- **The Moon and the Sun**: video with best-frame stacking and its own processing; the annotated Moon with
  seas, craters, mountains and landing sites, also live; “3D Moon”, a composite that fills the shadowed side with
  another of your Moon photos and adds a halo and stars; sunspots with their size and an estimate of the
  Wolf number; limb darkening, temperature and diameter of the disk.
- **Focus aids**: Bahtinov mask with a virtual crosshair and the offset in pixels, mask-free focusing from
  the colours of the star, and focusing on the Sun and the Moon from the limb width, with voice prompts.
  With an ASCOM motor focuser, **autofocus** by V-curve (several stars in the field, Sun and Moon) or with the
  Bahtinov mask, and calibration of the focuser step and backlash.
- **Stars apart** (optional, with StarNet2): object and stars are processed separately in the editor.
- **Polar alignment** for equatorial mounts, three-point (field-tested: from 11° to under 1′ in 10 minutes).
- **Public gallery**: the photos you mark are published, downsized, on scopepower.es with nothing to install
  (or on your own hosting, `hosting/LEEME.md`) so you can show them from your phone with the mini PC switched
  off, with their annotations and the planetarium with their footprints on the sky; no FITS, no videos, no
  exact observatory position.

## Language

The first step of the setup wizard asks for the language, and it can be changed at any time in
**Settings > Language** (or with `[Interfaz] idioma = en` in `config.ini`). It applies to every
phone and tablet connected and to the PC voice.

- **PC voice**: ScopePower picks the first English voice installed in Windows (David and Zira come
  with Windows). If you choose a voice in Settings > Voice announcements, that one is used as long
  as it is an English voice. Voices added from Windows Settings > Time & language > Speech become
  visible to ScopePower after running `herramientas\activar_voces_windows.bat` as administrator.
- **Voice commands** in the browser: “go to” followed by an object name or catalog number
  (M 31, NGC 7000, Andromeda Galaxy). Natural sentences, popular names that only exist in the
  Spanish alias list and dictating coordinates are not supported in English yet.
- **Object descriptions** and constellation texts have English versions; anything still missing
  falls back to Spanish.

Translations live in `traducciones/en/LC_MESSAGES/scopepower.po`. Corrections are very welcome:
see [CONTRIBUTING.md](CONTRIBUTING.md#textos-de-la-interfaz-y-traducción).

## Requirements

- Windows 10 or 11 (it uses COM, ASCOM and the Windows voice; it does not run on Linux or macOS).
- [ASCOM Platform 7](https://ascom-standards.org) and the ASCOM driver for your mount and camera.
  For a SynScan mount you also need Sky-Watcher's SynScan Pro app.
- [ASTAP](https://www.hnsky.org/astap.htm) with a star database (D05, D20 or D50). The installer
  downloads it if missing.
- Python 3.11. The installer installs it if it is not there.
- A phone or tablet on the same network as the PC. Nothing to install on the phone: it is a web page.

Tested cameras: Player One Saturn-C through ASCOM and through the native SDK. ZWO ASI, QHYCCD,
the ToupTek family (Altair, Ogma, RisingCam, SVBony, Omegon, MallinCam) and DirectShow webcams are
supported but untested with real hardware. If you have one and try it, please open an *issue*.

## Installation in three steps

1. Download or clone the repository on the PC that will sit next to the telescope.
2. Run `instalar_scopepower.bat` (it asks for administrator rights): it installs Python, creates
   its own environment in `%LOCALAPPDATA%\ScopePower`, opens port 5000 in the firewall, installs
   ASTAP if missing and creates the desktop shortcut.
3. Start ScopePower from the shortcut. The first time it opens the PC's browser to create the user
   (choose English at the top right) and launches the setup wizard (language, focal length, mount,
   camera, ASTAP, location). Then, from your phone, open the address the PC reads out over its
   speaker, or scan the QR code shown in the ScopePower window.

The details (drivers, voices, automatic start when the mini PC boots, updating the field PC) are
in [INSTALACION.md](INSTALACION.md), in Spanish.

## Trying it without a telescope or camera

ASCOM Platform includes simulators. In `config.ini` set:

```ini
[Dispositivos]
driver_telescopio = ASCOM.Simulator.Telescope
driver_camara = ASCOM.Simulator.Camera
exposicion_captura = 1
```

That is enough to go through the whole interface, GoTo, capture and stack synthetic frames.
Plate solving needs real sky images, so automatic centering will fail with the camera simulator
(that is expected). For object tracking there are also a fake mount and camera written in Python
(`[Seguimiento] simulador = true`).

For development without touching the installation you use at night, run the app from a copy of
the folder with its own `config.ini`: the app writes results to `static/`, `capturas/` and `datos/`.

## How it is built

| Part | Where |
|---|---|
| Web server and routes | `ScopePower.py` (Flask) |
| Mount (ASCOM and direct UDP) | `hardware.py`, `montura_ejes.py`, `aparcado.py`, `alineacion.py` |
| Cameras through native SDKs | `camara_sdk.py`, `camara_nativa.py`, `camara_zwo.py`, `camara_qhy.py`, `camara_toupcam.py`, `camara_webcam.py` |
| Stacking and processing | `apilado.py`, `apilado_incremental.py`, `procesado.py`, `darks.py`, `flats.py`, `rastros.py` |
| Plate solving and centering | `centrado.py`, `orientacion_camara.py`, `rotacion_camara.py` |
| Planetarium and catalogs | `static/atlas/`, `catalogo_offline.py`, `esta_noche.py`, `plan_sesion.py` |
| Special modes | `mosaico.py`, `cometa.py`, `seguimiento.py`, `disco.py`, `foto_dia.py`, `vivo_dia.py` |
| Interface | `templates/`, `static/css/`, `static/js/` |
| Language and translations | `idioma.py`, `static/js/i18n.js`, `traducciones/` |
| Test and measurement tools | `herramientas/` |

The configuration lives in `config.ini` (template in `config.example.ini`) and the secrets
(Astrometry.net key and session key) in `secretos.ini`; neither goes into git. The log is in
`logs/scopepower.log` and is always written in Spanish.

## Security

ScopePower is meant for a local network (the field Wi-Fi or your home network). It listens on all
the PC's interfaces with a user and password, but without HTTPS: **do not expose it to the
Internet** or put it behind an open port on your router.

## Contributing

*Issues* and *pull requests* are welcome, in English or Spanish: how to set up the environment,
test without equipment and what to attach to a bug report is in [CONTRIBUTING.md](CONTRIBUTING.md).
Code and comments are written in Spanish. The changes in each version are in
[CHANGELOG.md](CHANGELOG.md).

## License

ScopePower is distributed under the **GNU GPL v3** license (see [LICENSE](LICENSE)).

It includes third-party components with their own licenses:

- `client.py`: Astrometry.net client, © Dustin Lang, 3-clause BSD license.
- `static/atlas/`: Celestia Atlas planetarium engine (MIT), Astronomy Engine (MIT), HYG v4.1 star
  catalog (CC-BY-SA 4.0), OpenNGC (CC-BY-SA 4.0), comet elements from the Minor Planet Center and
  constellation lines from Stellarium. Details in `static/atlas/ORIGEN.md` and
  `static/atlas/THIRD_PARTY_NOTICES.md`.
- `catalogo_objetos.csv` and `catalogo_objetos_en.csv`: coordinates and magnitudes derived from
  OpenNGC (Mattia Verga, CC-BY-SA 4.0); names and descriptions are our own.
- `info_objetos/` and the constellation texts in `constelaciones/`: summaries from Wikipedia
  (CC-BY-SA 4.0), downloaded by the app itself.

Catalog data keep their CC-BY-SA license even though the code is GPL.
