# ScopePower

*[Read in English](README_en.md)*

Control de un telescopio y apilado de fotos en tiempo real desde el móvil. Un mini PC junto
a la montura ejecuta un servidor web (Flask) y habla con la montura y la cámara por ASCOM o por el
SDK nativo del fabricante; desde el móvil o la tablet, en la misma wifi, se apunta, se enfoca, se
apila y se revela sin tocar el PC.

> **English summary.** The app speaks English too (setup wizard, Settings > Language): see
> [README_en.md](README_en.md). ScopePower turns a small Windows PC next to the mount into a web server
> you control from your phone: a step-by-step guide for each kind of session, voice GoTo with automatic plate-solve centring (ASTAP), live
> stacking with darks and flats, an offline planetarium, a night planner, mosaics, comet stacking,
> solar/lunar video, guiding and annotation, focus aids, a public gallery and object tracking. It targets Sky-Watcher SynScan mounts (ASCOM or direct
> UDP) and Player One, ZWO, QHY, ToupTek-family and webcam cameras (ASCOM or native SDK). Windows
> only, English and Spanish UI. Licensed under the GPL-3.0; see [Licencia](#licencia) for third-party data.

Proyecto personal, probado en el campo con una montura Sky-Watcher AZ GoTo, un Evoguide 50 y una
cámara Player One Saturn-C. La app habla **español e inglés** (pantallas y voz del PC); el código y
los comentarios están en español.

![Nebulosa de la Laguna: 30 fotos de 20 s apiladas en vivo y reveladas en ScopePower](docs/capturas/resultado-lagoon.webp)

| Apilado en tiempo real | Plan de la noche |
|---|---|
| ![Apilado en vivo](docs/capturas/apilado-en-vivo.webp) | ![Plan de la noche](docs/capturas/plan-de-la-noche.webp) |
| **Editor de la galería** | **Enfoque con máscara de Bahtinov** |
| ![Editor](docs/capturas/editor-galeria.webp) | ![Enfoque](docs/capturas/camara-enfoque-bahtinov.webp) |
| **Cámara de día: el Sol** | **Estadísticas y opciones del apilado** |
| ![Modo día](docs/capturas/camara-modo-dia-sol.webp) | ![Estadísticas](docs/capturas/apilado-estadisticas.webp) |
| **Esta noche: qué observar hoy** | **Cronograma del plan de la noche** |
| ![Esta noche](docs/capturas/esta-noche.webp) | ![Cronograma del plan](docs/capturas/plan-cronograma.webp) |
| **Luna anotada** | **Manchas del Sol: grupos y tamaño** |
| ![Luna anotada](docs/capturas/luna-anotada.webp) | ![Manchas del Sol](docs/capturas/sol-grupos.webp) |

Más capturas en [docs/capturas](docs/capturas).

## Qué hace

- **Guía «¿Qué quieres hacer hoy?»**: el botón principal del inicio lleva de la mano, paso a paso y con un
  semáforo por comprobación, en el cielo profundo (también mosaicos y varios objetos en la noche), el Sol, la
  Luna, el paisaje, el enfoque y las fotos de calibración, hasta dejarlo todo a un toque de «Empezar».
- **GoTo por nombre o por voz** («ir a M31»), con catálogo local (OpenNGC, HYG, alias propios) y
  centrado automático por plate solving con ASTAP al terminar cada GoTo.
- **Apilado en vivo**: cada foto se alinea y se suma mientras se captura, con rechazo de las malas,
  darks y flats de biblioteca, detección de rastros de aviones y satélites y estirado multiescala.
- **Galería y editor**: revelado, recorte, giro y espejo, deconvolución, calibración de color con las
  estrellas, anotaciones de objetos NGC/IC y de los mares y cráteres de la Luna, y composición de
  cometas; el color y las curvas por puntos se retocan al instante en el propio dispositivo, aunque
  el mini PC esté apilando. La foto revelada se descarga también como TIFF de 16 bits para
  retocarla en Photoshop u otro programa.
- **Planetario sin Internet** (motor Celestia Atlas) con la posición del telescopio y el encuadre de
  la cámara; cada objeto con su contorno a tamaño real y si cabe en el campo o pide mosaico, y el
  «Cielo real» (fotos DSS que el PC guarda para el campo). «Esta noche» propone qué observar y el
  **plan de la noche** encadena objetos solo; las listas de **Telescopius** (por su API o el CSV exportado)
  entran en el plan con su encuadre. Se guardan varios planes con nombre y se elige cuál lanzar.
- **Modos especiales**: mosaico por teselas, apilado por el núcleo del cometa, seguimiento de
  objetos en movimiento con vídeo, foto y guiado de día por el disco del Sol o la Luna, timelapse.
- **Cámara**: foto de prueba, modo en vivo, enfoque asistido (Bahtinov y de día), darks y flats,
  biblioteca de calibración por exposición, ganancia, binning y temperatura del sensor.
- **Montura**: pad de velocidades, alineación por puntos, límites de altura, aparcado, vigilante
  del seguimiento sidéreo, acceso directo por UDP al SynScan Wi-Fi además de ASCOM.
- **Avisos por voz** en el PC, anuncio de la IP al arrancar,
  aviso de espacio en disco y punto de acceso wifi propio para el campo.
- **La Luna y el Sol**: vídeo con apilado de los mejores fotogramas y revelado propio; la Luna anotada con
  mares, cráteres, montes y alunizajes, también en directo; «Luna 3D», un montaje que rellena la zona en sombra
  con otra foto tuya de la Luna y añade halo y estrellas; manchas del Sol con su tamaño y una estimación del
  Número de Wolf; oscurecimiento del limbo, temperatura y diámetro del disco.
- **Ayudas al enfoque**: máscara de Bahtinov con cruceta virtual y desvío en píxeles, enfoque sin máscara por
  los colores de la estrella y enfoque del Sol y la Luna por la anchura del limbo, con avisos por voz.
  Con un enfocador motorizado ASCOM, **autoenfoque** por curva en V (varias estrellas del campo, Sol y Luna) o con la
  Bahtinov, y calibración del paso y la holgura del enfocador.
  Durante el apilado avisa si las estrellas engordan (el foco se ha ido con el frío): con enfocador reenfoca solo
  en el sitio, y sin él la montura va a la estrella brillante más cercana, enfocas con la Bahtinov y vuelve al
  objeto, recentrado, para seguir con el apilado, el plan o el mosaico.
- **Estrellas aparte** (opcional, con StarNet2): objeto y estrellas se procesan por separado en el editor.
- **Puesta en estación** para monturas ecuatoriales, de tres puntos (probada en campo: de 11° a menos de 1′ en 10 minutos).
- **Galería pública**: las fotos que marques se publican, reducidas, en scopepower.es sin instalar nada
  (o en tu propio hosting, `hosting/LEEME.md`) para enseñarlas desde el móvil con el mini PC apagado, con
  sus anotaciones y el planetario con sus huellas en el cielo; ni FITS, ni vídeos, ni la posición exacta
  del observatorio.

## Idioma

El primer paso del asistente de configuración pregunta el idioma, y se puede cambiar cuando se
quiera en **Configuración > Idioma** (o con `[Interfaz] idioma = es | en` en `config.ini`). Vale para
todos los móviles y tablets conectados y para la voz del PC, que usa la primera voz de Windows del
idioma elegido. Las traducciones están en `traducciones/`; cómo añadir textos o mejorar la
traducción, en [CONTRIBUTING.md](CONTRIBUTING.md#textos-de-la-interfaz-y-traducción).

## Requisitos

- Windows 10 u 11 (usa COM, ASCOM y la voz de Windows; no funciona en Linux ni macOS).
- [ASCOM Platform 7](https://ascom-standards.org) y el driver ASCOM de la montura y de la cámara.
  Para la montura SynScan hace falta también la app SynScan Pro de Sky-Watcher.
- [ASTAP](https://www.hnsky.org/astap.htm) con una base de datos de estrellas (D05, D20 o D50).
  El instalador lo descarga si falta.
- Opcional: [StarNet2](https://starnetastro.com/) (Command-line Tools), para separar las estrellas
  del apilado y procesarlas aparte en el editor de la galería. Es un programa de otro autor con
  su propia licencia (gratis), que se acepta al instalarlo; ScopePower no lo incluye, solo lo
  ejecuta si está. Necesita el [Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe)
  de Microsoft (x64), que su instalador no trae y un Windows recién instalado no tiene.
- Python 3.11. El instalador lo pone si no está.
- Un móvil o tablet en la misma red que el PC. Nada que instalar en el móvil: es una web.

Cámaras probadas: Player One Saturn-C por ASCOM y por SDK nativo. Están preparadas, pero sin
probar con hardware real, las ZWO ASI, QHYCCD, la familia ToupTek (Altair, Ogma, RisingCam,
SVBony, Omegon, MallinCam) y las webcams por DirectShow. Si tienes una y la pruebas, cuéntalo en
un *issue*.

## Instalación en tres pasos

1. Descarga o clona el repositorio en el PC que irá junto al telescopio.
2. Ejecuta `instalar_scopepower.bat` (pide permisos de administrador): instala Python, crea un
   entorno propio en `%LOCALAPPDATA%\ScopePower`, abre el puerto 5000 en el cortafuegos, instala
   ASTAP si falta y crea el acceso directo del escritorio.
3. Arranca ScopePower desde el acceso directo. La primera vez abre el navegador del PC para crear
   el usuario y lanza el asistente de configuración (focal, montura, cámara, ASTAP, ubicación).
   Después, desde el móvil, entra en la dirección que el PC dicta por el altavoz o escanea el código
   QR que aparece en la ventana de ScopePower.

Los detalles (drivers, voz en español, arranque automático al encender el mini PC, actualización
del PC de campo) están en [INSTALACION.md](INSTALACION.md).

## Probarlo sin telescopio ni cámara

ASCOM Platform trae simuladores. En `config.ini` pon:

```ini
[Dispositivos]
driver_telescopio = ASCOM.Simulator.Telescope
driver_camara = ASCOM.Simulator.Camera
exposicion_captura = 1
```

Con eso se puede recorrer toda la interfaz, hacer GoTo, capturar y apilar fotos sintéticas. El
plate solving necesita fotos reales del cielo, así que el centrado automático fallará con el
simulador de cámara (es normal). Para el seguimiento de objetos hay además una montura y una cámara
falsas en Python (`[Seguimiento] simulador = true`).

Para desarrollar sin tocar la instalación de uso, conviene ejecutar la app desde una copia de la
carpeta con su propio `config.ini`: la app escribe resultados en `static/`, `capturas/` y `datos/`.

## Cómo está hecho

| Parte | Dónde |
|---|---|
| Servidor web y rutas | `ScopePower.py` (Flask) |
| Montura (ASCOM y UDP directo) | `hardware.py`, `montura_ejes.py`, `aparcado.py`, `alineacion.py` |
| Cámaras por SDK nativo | `camara_sdk.py`, `camara_nativa.py`, `camara_zwo.py`, `camara_qhy.py`, `camara_toupcam.py`, `camara_webcam.py` |
| Apilado y procesado | `apilado.py`, `apilado_incremental.py`, `procesado.py`, `darks.py`, `flats.py`, `rastros.py` |
| Plate solving y centrado | `centrado.py`, `orientacion_camara.py`, `rotacion_camara.py` |
| Planetario y catálogos | `static/atlas/`, `catalogo_offline.py`, `esta_noche.py`, `plan_sesion.py` |
| Modos especiales | `mosaico.py`, `cometa.py`, `seguimiento.py`, `disco.py`, `foto_dia.py`, `vivo_dia.py` |
| Interfaz | `templates/`, `static/css/`, `static/js/` |
| Idioma y traducciones | `idioma.py`, `static/js/i18n.js`, `traducciones/` |
| Herramientas de prueba y medida | `herramientas/` |

La configuración vive en `config.ini` (plantilla en `config.example.ini`) y los secretos
(clave de Astrometry.net y clave de sesión) en `secretos.ini`; ninguno de los dos va
a git. El log está en `logs/scopepower.log`.

## Seguridad

ScopePower está pensado para una red local (la wifi del campo o la de casa). Escucha en todas las
interfaces del PC con usuario y contraseña, pero sin HTTPS: **no lo expongas a Internet** ni lo
pongas detrás de un puerto abierto en el router.

## Colaborar

Las *issues* y los *pull requests* son bienvenidos: cómo montar el entorno, probar sin equipo y
qué adjuntar en un fallo está en [CONTRIBUTING.md](CONTRIBUTING.md). El código y los comentarios
se escriben en español. Los cambios de cada versión están en [CHANGELOG.md](CHANGELOG.md).

## Licencia

ScopePower se distribuye bajo la licencia **GNU GPL v3** (ver [LICENSE](LICENSE)).

Incluye componentes de terceros con sus propias licencias:

- `client.py`: cliente de Astrometry.net, © Dustin Lang, licencia BSD de 3 cláusulas.
- `static/atlas/`: motor de planetario Celestia Atlas (MIT), Astronomy Engine (MIT), catálogo de
  estrellas HYG v4.1 (CC-BY-SA 4.0), OpenNGC (CC-BY-SA 4.0), elementos de cometas del Minor Planet
  Center y líneas de constelaciones de Stellarium. Detalle en `static/atlas/ORIGEN.md` y
  `static/atlas/THIRD_PARTY_NOTICES.md`.
- `catalogo_objetos.csv` y `catalogo_objetos_en.csv`: coordenadas y magnitudes derivadas de OpenNGC
  (Mattia Verga, CC-BY-SA 4.0); los nombres y descripciones son propios.
- `info_objetos/` y los textos de las constelaciones de `constelaciones/`: resúmenes de Wikipedia
  (CC-BY-SA 4.0) que descarga la propia app.

Los datos de catálogo conservan su licencia CC-BY-SA aunque el código sea GPL.
