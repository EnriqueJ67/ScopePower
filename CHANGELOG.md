# Historial de cambios

Formato: una entrada por versión, con lo nuevo, lo cambiado y lo arreglado. Las fechas son del
día de la release. El número de versión vive en `version.py`.

## 1.14.0 · 2027-01-01

El apilado aguanta solo toda la noche: voltea en el meridiano, corrige la deriva del encuadre y, al acabar, guarda la
foto y detiene la montura. Las pantallas principales caben enteras en la tablet.

**Sin probar todavía con equipo real**, solo con montura y cámara simuladas: el final automático de la noche y la ida a
la posición de inicio, la espera para recentrar tras el volteo y el enfocador motorizado. La primera noche, quédate cerca
mientras acaba. El final automático no cubre que se cuelgue o se apague el PC: deja puestos los límites de la montura o
de su driver. El volteo de meridiano y la corrección de la deriva ya se han usado en el campo.

- Nuevo: volteo de meridiano automático en monturas alemanas durante el apilado. Espera si la foto acabaría
  después, gira la montura, recentra y sigue; si no puede girar, deja el apilado en pausa. Si tras el volteo no se ven
  estrellas para recentrar (nubes, un árbol), espera sin hacer fotos y lo reintenta cada 2 minutos; si se centra pero
  no llega a la tolerancia, sigue y avisa. `[Meridiano]` en `config.ini`.
- Nuevo: corrección de la deriva del campo. Mide con cada foto alineada cuánto se va el encuadre y lo devuelve a
  su sitio entre fotos. Interruptor en Apilado > Opciones; `[Deriva]` en `config.ini`.
- Nuevo: enfocador motorizado por ASCOM, con autoenfoque (curva en V o Bahtinov) sobre estrellas, Sol o Luna y
  calibración automática del paso y la holgura. `[Enfocador]` en `config.ini`.
- Nuevo: aviso cuando las estrellas engordan porque se ha ido el foco, y botón «Foco» en Apilado para reenfocar
  sin cortar el apilado, el plan ni el mosaico: con el enfocador, en el sitio; sin él, va a una estrella brillante,
  enfocas con la Bahtinov y vuelve. `[Reenfoque]` en `config.ini`.
- Nuevo: la ubicación y la hora se ponen solas desde el móvil al abrir la app. La hora no se toca con la montura ya
  alineada ni con un trabajo en marcha. Con la app abierta en varios equipos manda el móvil o la tablet, no el PC.
  Interruptor en Configuración.
- Nuevo: el apilado acaba la noche solo. Cuando el objeto baja de la altura mínima (25° de fábrica), amanece, terminan
  el plan o el mosaico, o algo falla y nadie lo atiende en 10 minutos, para las fotos, detiene la montura, guarda en la
  galería y deja un resumen en Inicio y Apilado. Un plan con un fallo pasa al objeto siguiente. Viene activado; se
  cambia en Configuración o en Apilado > Opciones, `[FinNoche]` en `config.ini`.
- Nuevo: a elegir, al acabar la noche la montura va a su posición de inicio. No queda aparcada: se sigue con un GoTo,
  también desde un plan o un mosaico. Para apagarla después, usa antes «Aparcar la montura».
- Nuevo: «Importar FITS» en la galería, para apilados de Siril, DeepSkyStacker u otros programas.
- Nuevo: «Descargar TIFF de 16 bits» en el editor de la galería, sin firma, para retocar en otro programa.
- Cambiado: las pantallas principales caben enteras en la tablet apaisada y en el móvil sin bajar la página, y en
  Apilado la foto en tiempo real ocupa todo el alto.
- Cambiado: al editar una foto se conserva el lugar donde se hizo, en vez de poner la ubicación actual.
- Cambiado: las listas de Telescopius valen también en español. Los planetas, la Luna, los cometas y los asteroides
  se apuntan donde están en ese momento, y el Sol no entra en ningún plan.
- Cambiado: en la puesta en estación, los botones quedan siempre a la vista y, en la tablet apaisada, la foto va al lado
  de las instrucciones.
- Arreglado: «Esta noche» salía vacía si la lista de cometas descargada traía uno sin órbita.
- Arreglado: la foto de la puesta en estación podía verse negra al leerse a medio escribir.
- Arreglado: con varios GoTo seguidos, el centrado del anterior ya no devuelve el telescopio. Tampoco si el GoTo
  llega durante el volteo de meridiano o mientras centra el plan, ni al aparcar.
- Arreglado: el volteo y el reenfoque vuelven al encuadre de las fotos, también si se afinó con «Apunta aquí» o con
  el pad.
- Arreglado: si el telescopio no puede volver de la estrella de enfoque, el apilado queda en pausa en vez de apilar
  la estrella; y si el autoenfoque falla a medias, el enfocador vuelve a donde estaba.
- Arreglado: manchas negras, blancas y naranjas en nebulosas que rodean una estrella brillante (M 42).
- Arreglado: el dithering sobre una nebulosa brillante ya no se toma por luz parásita.
- Arreglado: los cúmulos con nebulosa (M 42) usan el procesado de nebulosas y no el de cúmulos.
- Arreglado: `copiar_a_campo.bat` no pisa las listas de cometas y asteroides más nuevas del equipo de campo.

## 1.13.0 · 2026-12-12

El planetario dice si un objeto cabe en el campo y enseña el cielo real, y el plan de la noche admite
varios planes, mosaicos y las listas de Telescopius.

- Nuevo: en el planetario, la ficha del objeto (y la de «Esta noche») da su tamaño y si cabe con el giro
  de la cámara («ocupa el 58 % del campo»), si cabría girándola o qué mosaico pide, con un botón que abre
  el mosaico ya montado sobre él. El objeto elegido y los cúmulos llevan su contorno a tamaño real.
- Nuevo: panel 📐 Encuadre en el planetario, con el campo de la cámara (sin cámara conectada, el de la
  última foto, para planificar en casa) y un regulador para girar el rectángulo a mano. El rectángulo y la
  rejilla del mosaico usan ya el mismo giro.
- Nuevo: interruptor «Cielo real» con las fotos DSS en color de fondo. Pasan por el PC y se guardan en
  `datos/dss`; «Guardar el cielo del plan para el campo» las descarga en casa para verlas en el campo sin
  Internet. Tope en `[Planetario] dss_cache_mb` (2000 MB por defecto).
- Nuevo: gráfica de la altura del objeto durante la noche, con el día, los crepúsculos, la altura mínima y
  la marca de ahora: en el panel del planetario, en cada tarjeta de «Esta noche» y, en pequeño y con su
  franja resaltada, en cada objeto del plan.
- Nuevo: el buscador del planetario encuentra por nombre común, sin tildes y en los dos idiomas
  («corazon», «Heart Nebula»).
- Nuevo: listas de Telescopius en el plan de la noche, con el centro y el giro del encuadre. «Importar»
  acepta el CSV que exporta Telescopius (sin clave ni Internet), y el botón 🔭 Telescopius trae una lista
  por la API con tu clave, que se guarda en `secretos.ini` (`telescopius_clave`). El botón 📐 de la ficha
  abre el planetario con ese encuadre y ese giro.
- Nuevo: varios planes con nombre. En Apilado un desplegable elige cuál lanzar, y se pueden crear,
  renombrar y borrar. «Añadir al plan» pregunta a qué plan va cuando hay más de uno.
- Nuevo: un objeto del plan puede ser un mosaico. El panel Mosaico del planetario tiene su «Añadir al
  plan», y cuando le toca el plan hace el mosaico entero (GoTo y centrado de cada tesela, apilado,
  combinación y galería).
- Nuevo: «Añadir al plan» desde el planetario, también para un campo elegido a dedo, con nombre propio. En
  el plan se puede renombrar cualquier entrada y activar o desactivar objetos sin borrarlos.
- Nuevo: en el panel Mosaico del planetario, deslizador «Relleno de las teselas» para ver lo que hay
  detrás e interruptor «📌 Fijar el mosaico aquí» para mover el mapa sin que cambie el encuadre. Si el
  panel no cabe en la pantalla, se desplaza por dentro.
- Cambiado: la baldosa «Esta noche» del menú funciona sin el equipo conectado.
- Arreglado: la galería pública se puede publicar desde dos equipos (el del campo y el de casa) sin que uno
  borre las fotos del otro; hace falta esta versión en los dos. El «Enlace público» ya no da 404 mientras
  la foto se está subiendo.
- Arreglado: una foto retocada en el editor sale en el planetario y en el cielo de la galería pública con
  sus ajustes y sin la firma, en vez de revelada de nuevo desde el FITS con los ajustes por defecto.

## 1.12.0 · 2026-12-08

El editor de fotos aprovecha la pantalla grande y deja acercarse a la foto, y la ubicación del móvil
funciona en el campo sin Internet.

- Nuevo: en una pantalla de 1400 px de ancho o más, el editor de fotos y el de día ocupan todo el ancho:
  la foto se hace tan grande como quepa a lo alto de la pantalla y los controles quedan en una columna
  fija a la derecha. En la tablet y el móvil todo sigue igual.
- Nuevo: zoom en el visor de los editores, hasta ×8: rueda del ratón hacia el puntero, arrastrar para
  moverse, pellizco en la tablet, doble clic o doble toque, y botones − / + / foto entera. El zoom se
  mantiene al cambiar entre Original, Anterior y Reprocesada, para comparar la misma zona. El cuentagotas
  y el centro del encuadre siguen marcando el punto que se toca.
- Nuevo: en una pantalla grande, la vista previa del editor llega a la media resolución a la que se
  calcula (unos 2000 px en una foto de 4006, 1504 en una de 3008) en vez de a 1200. En la tablet por el
  wifi del campo sigue a 1200.
- Nuevo: botón «Resolución completa» en el editor. Procesa la foto entera como al guardar, sin guardarla,
  y la enseña como la vista «Completa» para revisarla al 100 % con el zoom. Si después se tocan los
  ajustes, avisa de que es la de los ajustes de antes.
- Arreglado: en el campo, «Usar la ubicación de este móvil» fallaba siempre a los 25 s: sin Internet en la
  wifi del mini PC solo queda el GPS en frío, que tarda minutos. Ahora, con el permiso ya concedido, cada
  pantalla escucha el GPS en segundo plano hasta 10 minutos sin bloquear nada. Si la posición queda a más
  de 1 km de la guardada, sale un chip en la cabecera con la distancia; un toque la guarda, nunca cambia
  sola. En Alineación sale un aviso con «Usar la del GPS», y el botón de Configuración espera hasta 3
  minutos.

## 1.11.2 · 2026-12-08

Bajar el brillo del fondo de cielo ya no apaga la nebulosa, y las estrellas brillantes pierden su halo azul.

- Arreglado: en el editor y en el apilado, bajar «Brillo del fondo de cielo» oscurecía toda la foto, también
  la nebulosa (en el Alma y Corazón, al llevar el cielo de 0,10 a 0,02). El deslizador cambiaba la forma de
  toda la curva del estirado. Ahora la forma la da el estilo y, por debajo de su valor, el deslizador baja
  solo el cielo: lo que pasa del doble del cielo no cambia. Subirlo por encima del estilo sigue aclarando todo.
- Arreglado: con las estrellas aparte, alrededor de las estrellas brillantes quedaban bolas azules (la luz
  desenfocada del refractor). Solo se quitaba el halo de las saturadas, y en el mosaico del Alma y Corazón
  ninguna llegaba a saturar. Ahora se quita también el de las brillantes, midiéndolo más cerca de la
  estrella para no llevarse la nebulosa de alrededor. La casilla pasa a llamarse «Quitar el halo de las
  estrellas brillantes»; desmárcala si alrededor de ellas hay nebulosa de verdad, como en las Pléyades.

## 1.11.1 · 2026-12-08

Los mosaicos y los objetos de SIMBAD vuelven a salir anotados en la galería.

- Arreglado: un mosaico no se anotaba en la galería, y en el log se repetía «ASTAP no resolvió…» cada vez
  que se abría. ASTAP no resuelve campos de varios grados (el Alma y el Corazón en 2×3 ocupa 6,8° × 4,7°) y
  la cabecera del mosaico traía la escala de una sola tesela. Ahora se usa la posición en el cielo que ya
  calcula la fusión del mosaico (la misma del planetario, a 1–3 px de la de ASTAP): sale al instante y sin
  ASTAP.
- Arreglado: SIMBAD no añadía objetos a las anotaciones desde finales de noviembre. El CDS de Estrasburgo
  tiene un incidente de ciberseguridad y su SIMBAD no responde; ahora se usa el espejo de Harvard cuando el
  CDS falla. Si no responde ninguno, la galería lo vuelve a intentar más tarde en vez de quedarse sin ellos.

## 1.11.0 · 2026-12-08

Menos fotos perdidas en sesiones con satélites, nebulosas brillantes o la lente empañada.

- Cambiado: una foto con el rastro de un satélite o un avión ya no se tira. Se apila entera menos la franja
  del rastro, que se deja fuera solo en esa foto (ahí el apilado tiene una foto menos; no se inventan
  píxeles). La foto sigue apareciendo en Galería › Rastros. Para volver al descarte de antes,
  `[Apilado] reparar_rastros = false`.
- Arreglado: el borde brillante de una nebulosa (por ejemplo la de Orión con la lente empañada) se tomaba por
  un rastro y se tiraba la foto. Ahora un rastro solo cuenta si la recta tiene luz a lo largo de al menos la
  mitad de su longitud. En la sesión del 7-dic eran falsos 34 de los 47 descartes por rastro.
- Nuevo: «Aceptar todas las fotos», en Apilado › Opciones. Para acabar una sesión cuando la calidad se
  estropea (lente empañada, nubes finas): quita el descarte por calidad, el de luces parásitas y los filtros
  de la foto de referencia. Solo se quedan fuera las fotos que ASTAP no resuelve o que no se pueden alinear.
  En Datos se ve cuántas se han salvado. También en `config.ini`, `[Apilado] aceptar_todas = true`.
- Nuevo: el botón «Darks» del apilado sale también con el mosaico y el plan de la noche en marcha, para
  hacer darks nuevos a media sesión cuando cambia la temperatura. Antes el mosaico reanudaba la exposición a
  los 2 s, con la tapa puesta.

## 1.10.0 · 2026-12-07

Nebulosas que llenan todo el campo sin perder el fondo al quitar el gradiente.

- Nuevo: «Sin muestras de cielo», cuarto modelo para quitar el gradiente en el editor (pestaña Detalle, en «Más ajustes», junto a
  Automático, Rejilla y Polinomio). No busca trozos de cielo limpio: ajusta un fondo suave a toda la foto y
  aparta en cada vuelta lo que sobresale, con un margen alrededor. En campos llenos de nebulosa, donde la
  rejilla y el polinomio toman nebulosa por cielo y la restan, conserva mucha más nebulosa difusa (con la
  Norteamérica unas 4 veces y con la Trompa unas 10) con el cielo igual de plano. Se elige a mano; el
  Automático no lo usa todavía. También en `config.ini`, `[Procesado] modelo_gradiente = sin_muestras`.

## 1.9.1 · 2026-12-04

Revisión de la 1.9.0: el editor de la galería abre al momento las fotos ya editadas.

- Cambiado: al abrir una foto ya editada, el editor enseñaba el «Original» del apilado y procesaba otra vez
  la vista previa para llegar a lo que ya estaba guardado (17 s o más en un mini PC). Ahora abre con la foto
  tal como está en la galería y, si nada ha cambiado, sin volver a procesar: con el Mago, de unos 10 s a
  1,4 s. El original se pide al tocar «Original». La vista previa procesada se guarda en
  `static/fotos/vistas/` (como mucho 80 ficheros de ~1 MB) y se rehace sola si cambia la foto, un ajuste
  que procesa el PC o la versión de la app; los ajustes que aplica la tablet (brillo, color, curvas,
  realce, freno de la saturación…) no obligan a procesar otra vez.

## 1.9.0 · 2026-12-04

Nebulosas y galaxias débiles mucho mejor reveladas en el editor, y aviso de versión nueva en el Inicio.

- Nuevo: el Inicio enseña la versión instalada y, si hay Internet y una versión más reciente publicada, un
  aviso «Versión X disponible: actualizar». Al pulsarlo se abre Configuración con lo que trae y el botón para
  actualizar. La app lo consulta sola al arrancar y cada 6 horas; sin Internet no avisa de nada. Se apaga con
  `comprobar_actualizaciones = false` en `[General]`. A partir de esta versión ya no hace falta entrar en
  Configuración para enterarse.
- Nuevo: «Realce» en la pestaña Luz del editor (con las estrellas aparte). Sube lo más débil de la nebulosa
  sin tocar las estrellas ni el cielo, para que salga del fondo poco a poco. En un campo lleno de nebulosa
  toma como cielo las nubes oscuras.
- Nuevo: «Quitar el halo de las estrellas saturadas» en la pestaña Estrellas: resta de la capa sin estrellas
  el halo azulado que deja la separación alrededor de las estrellas más brillantes.
- Nuevo: «Frenar los colores chillones» en «Más ajustes» de Color, encendido de serie. Al subir la saturación,
  los colores que ya estaban muy saturados (morados, rojos) se frenan con suavidad en vez de dispararse.
- Cambiado: «Quitar gradiente» toma muestras solo del cielo de verdad, sin la nebulosa débil, y el modelo solo
  sigue lo grande, así que ya no se come el halo del objeto. En «Más ajustes» de Detalle hay un ajuste
  avanzado plegado: el modelo («Automático», de serie, «Rejilla» o «Polinomio de grado 4», muy suave, para
  campos llenos de nebulosa), la rejilla (automática o de 6 a 32) y «Ver el fondo que se resta» para ver qué
  quita. La vista previa dice qué modelo ha usado el automático.
- Cambiado: el estirado ya no hace escalón en las zonas débiles, y el punto neutro del color se toma en las
  zonas más oscuras del cielo, no en la media.
- Arreglado: los apilados anteriores a la 1.7.3 enseñaban en el editor bolas rojas, verdes y azules (píxeles
  calientes que el dark no quitaba) y una tira de colores en el borde. Ahora el editor las tapa al abrirlos,
  sin tocar el FITS.
- Nuevo: deslizador de intensidad de los nombres de la Luna (galería, Cámara y galería pública): con menos
  intensidad las líneas y los nombres son más finos y la Luna se ve mejor. Empieza al 60 %.

## 1.8.1 · 2026-12-02

Revisión de seguridad de la 1.8.0: Pillow, la librería de imágenes, pasa a la versión 13.0.0.

- Cambiado: Pillow 12.3.0 → 13.0.0, que arregla 43 fallos de seguridad conocidos (5 críticos) al abrir
  ficheros de imagen preparados a propósito (TIFF, PDF, GIF, FlashPix, EPS…). En ScopePower el riesgo era
  bajo, porque solo abre las fotos que hace la propia app y la web no deja subir imágenes, pero así ninguna
  instalación arrastra esos fallos. Las fotos, la firma y las anotaciones salen exactamente igual que antes.
- Al actualizar desde «Actualizar» se instala la nueva versión de Pillow con pip: hace falta conexión a
  Internet esa vez (unos 7 MB).

## 1.8.0 · 2026-12-02

Puesta en estación más ágil: las fotos del ajuste de los tornillos son mucho más cortas.

- Nuevo: mientras se ajustan los tornillos de altura y acimut, las fotos ya no exponen siempre 5 s. Empiezan
  en 0,5 s, así que el efecto de cada giro se ve casi al momento. Si una foto no resuelve, la siguiente sube
  un escalón (0,5 → 1 → 2 → 3 → 5 s) hasta la exposición de la medición, sin que eso cuente como fallo; tras
  unas cuantas resueltas seguidas prueba a bajar otra vez. La línea de estado del ajuste dice con cuánto se
  expuso cada foto. Las tres fotos de la medición siguen con la exposición de siempre. Se cambia con
  `exposicion_ajuste_minima` en `[PuestaEnEstacion]` (vacía = como antes).

## 1.7.5 · 2026-11-28

Revisión de la 1.7.4: el Sol con la montura en ecuatorial y el vídeo del timelapse.

- Arreglado: con la montura en modo ecuatorial, «Centrar este punto» llevaba el Sol a otro sitio y «Mantener el
  disco centrado» daba bandazos cada vez mayores hasta perderlo (28-nov: 2,1′ → 2,8′ → 3,6′ → 4,4′ → 4,9′). La
  app calculaba la orientación de la cámara como si fuera fija respecto al horizonte, que solo vale en una
  altacimutal; en una ecuatorial va fija respecto a AR/Dec y, con el Sol de ese día, la orientación de la
  noche del 26 estaba girada 75°. Ahora, con una ecuatorial, la orientación se rehace para la hora y la
  dirección de cada uso (y gira 180° si la montura pasa al otro lado del pilar). Vale también para
  sincronizar con el disco, el mosaico y la orientación del Sol en el número de Wolf.
- Arreglado: el vídeo del timelapse no se podía ver: se grababa en un MP4 con un códec que Chrome no
  reproduce. Ahora es un WebM (VP8), que se ve en la propia página y ocupa poco (6 MB las 523 fotos del
  28-nov). Los vídeos viejos ofrecen «Rehacer vídeo».
- Arreglado: en el editor de las fotos de día (y en el timelapse), subir el «Detalle» dejaba un anillo
  negro alrededor del Sol, muy artificial. El realce tomaba como parte del disco el resplandor de
  alrededor y lo hundía a negro; ahora solo trabaja dentro del disco (con sus manchas) y el borde queda
  como con el detalle a 0.
- Nuevo: con el Sol o la Luna, el disco se centra en cada foto del vídeo, aunque se haya movido por el
  encuadre; y con el Sol se quitan las fotos en que algo lo tapa (árboles, cables, nubes espesas).
- Nuevo: los timelapses salen en la galería. Su página tiene el vídeo y los mismos ajustes que el editor
  de las fotos de día (exposición, contraste, detalle, nitidez, color y firma): se ven sobre el primer
  fotograma y, con «Revelar las fotos con estos ajustes», se aplican a todas al rehacer el vídeo. Las fotos
  no se tocan, así que se puede probar tantas veces como se quiera. Revelar tarda bastante más que montar
  las fotos tal cual (6 minutos las 441 fotos del 28-nov en el PC de casa).

## 1.7.4 · 2026-11-28

Revisión de la 1.7.3: darks nuevos a mitad del apilado, sin cortarlo.

- Nuevo: con el apilado en tiempo real en marcha, el botón «Darks» de la pantalla Apilado lo pausa, espera a
  que termine la foto en curso, pide poner la tapa, hace los darks con la exposición, la ganancia y el
  binning de la sesión, a la temperatura que tenga el sensor en ese momento, pide quitar la tapa y sigue
  apilando. Las fotos siguientes usan solas el dark nuevo; las ya apiladas se quedan como estaban. La app lo
  ofrece sola cuando el sensor se aleja de la temperatura del dark (pasó el 26-nov: de 17,4 °C a 14,8 °C con
  un dark de 20 °C). Se puede cancelar antes de tapar (sigue sin darks nuevos) o durante los darks.

## 1.7.3 · 2026-11-27

Revisión de la 1.7.2: sin las manchas de colores ni la tira del borde en los apilados.

- Arreglado: en algunos apilados salían bolitas rojas, azules o verdes repartidas por la foto. Eran unos
  pocos píxeles calientes que el dark no puede corregir: los que se saturan, los que se encienden y se apagan
  solos, y los que el dark resta de más cuando el sensor se enfría durante la sesión. Con el dither caían
  varias fotos seguidas en el mismo sitio del cielo, el apilado no los quitaba y el revelado los convertía en
  bolas de color. Ahora, antes de pasar cada foto a color, los píxeles sueltos que se salen muchísimo de los
  de su color se cambian por la mediana de esos (la «corrección cosmética»). Las estrellas no se tocan: suben
  también los píxeles de al lado. Se puede apagar con `correccion_cosmetica = false` en `[Apilado]`.
- Arreglado: en el apilado incremental, la primera y la última columna y fila de la foto solo recibían la
  foto de referencia y salía una tira con cinco veces el ruido, que el revelado volvía de colores. Ahora
  reciben todas las fotos que las cubren.

## 1.7.2 · 2026-11-27

Revisión de la 1.7.1: la Luna de noche sin pasar por un «Modo día», y sus vídeos en Cámara.

- Cambiado: el «Modo día» de Cámara se llama ahora «Sol, Luna y paisaje» (y su pestaña, «Sol y Luna»). Es la
  exposición automática para el Sol, la Luna y el paisaje, y vale igual de noche: para grabar la Luna había que
  activar un modo llamado «día» en plena noche. Funciona como antes; solo cambia el nombre.
- Nuevo: un GoTo a la Luna o al Sol pone solo «Sol, Luna y paisaje» con ese objetivo, y un GoTo a cualquier
  otra cosa lo quita y devuelve la montura al seguimiento sidéreo en cuanto termina de moverse. Con Cámara
  abierta, se ve al volver a la página. El Sol sigue pidiendo la confirmación del filtro solar antes de exponer.
- Arreglado: los vídeos de la Luna no salían en el panel de vídeos de Cámara, que enseña los tres últimos. La
  lista iba por orden alfabético inverso y los del Sol quedaban siempre delante; ahora va por fecha.

## 1.7.1 · 2026-11-27

Revisión de la 1.7.0 con tres arreglos vistos en la noche del 26-nov.

- Arreglado: enfocando en vivo con la máscara de Bahtinov sobre una estrella no muy brillante (Deneb), la app
  no decía nunca «Bahtinov centrada» aunque la cruz estuviera perfecta. Para darla por centrada mira los
  fotogramas de los últimos 2 segundos y pide al menos tres; con estrellas así cada fotograma tarda más de un
  segundo y nunca cabían tres. Ahora usa siempre los tres últimos, tarden lo que tarden.
- Arreglado: después de enfocar desde Cámara, la guía «¿Qué quieres hacer hoy?» decía «No consta que hayas
  enfocado esta noche». Solo lo apuntaba al pulsar «Hecho, siguiente» dentro de la propia guía. Ahora queda
  apuntado solo en cuanto la Bahtinov sale centrada, la relación de colores dice «Enfocado» o el borde del
  Sol o de la Luna está en la zona buena, se enfoque desde donde se enfoque.
- Arreglado: en campos con muchas estrellas (la Vía Láctea) se colaban en el apilado fotos con rastros de
  satélite o de avión. Al cruzar tantas estrellas el rastro quedaba a trozos y no se reconocía. Ahora se unen
  los trozos, comprobando que entre las estrellas el rastro tiene luz de verdad para no confundir una fila de
  estrellas con un rastro. En las fotos de esa noche aparecen dos rastros que antes pasaban, y uno más en las
  de abril de 2025, sin ningún falso aviso.

## 1.7.0 · 2026-11-23

Lo principal: «Luna 3D», un montaje hecho con tus propias fotos de la Luna en el que se ve la esfera entera, con
la zona en sombra rellena, halo y estrellas. Y un arreglo para los PC recién instalados, donde la app podía
cerrarse sola al abrir el asistente de configuración.

- Nuevo: «Luna 3D», un montaje con una foto de la Luna de la galería para que se vea la esfera entera y no
  solo la parte iluminada. En el visor de la galería, las fotos de la Luna que tienen su imagen en crudo llevan
  el botón «Luna 3D», que abre su pantalla: la zona en sombra se rellena con otra foto de la Luna más
  iluminada (la más llena de la galería, que se coloca sola sobre la fase corrigiendo tamaño, giro y
  libración) y, donde esa no llega o si no hay ninguna, con el mapa lunar de la app; alrededor va un halo
  sacado de la propia foto y, de fondo, las estrellas de un apilado de noche de la galería. Tres controles
  (luz en la sombra, halo y brillo de las estrellas) con vista previa, y «Guardar en la galería» deja una foto
  nueva con el norte arriba, sin tocar la original.
- El montaje no es una fotografía y lo dice: se guarda como «Luna (montaje)», que es el nombre que llevan la
  firma y la galería pública, y en vez del tiempo de exposición pone cuántas fotos entran. Sus anotaciones
  (mares, cráteres, alunizajes) salen en su sitio.
- Arreglado: en un PC recién instalado, ScopePower podía cerrarse solo, sin ningún mensaje, al abrir el
  asistente de configuración. El asistente pide a la vez la lista de monturas y la de cámaras, y leer la
  lista de drivers de ASCOM desde dos sitios a la vez hacía fallar a Windows (pasaba pocas veces). Ahora las
  listas se leen una detrás de otra.

## 1.6.0 · 2026-11-21

Lo principal: «Actualizar desde GitHub» ya no necesita Git. Baja la última versión publicada y la instala sola en
cualquier carpeta de ScopePower, con copia de seguridad y vuelta atrás, sin tocar la configuración ni las fotos.

- Cambiado: «Actualizar desde GitHub» ya no necesita Git ni que la carpeta sea un clon. Baja el ZIP de la
  última release y lo copia encima, así que funciona igual con una carpeta copiada a mano, descomprimida de
  un ZIP, traída en un pendrive o clonada. Desaparecen los avisos «no está instalado Git» y «esta carpeta no
  es un clon de GitHub».
- Nuevo: la versión nueva se descarga y se comprueba con ScopePower todavía en marcha (ZIP íntegro, ficheros
  clave, número de versión y código que compila). Si no hay Internet o la descarga llega mal, se dice en la
  página y la app ni se cierra.
- Nuevo: antes de cambiar nada se guarda en `_backup\<versión anterior>\` lo que se va a sobrescribir o
  borrar (solo la última copia). Si algo falla a mitad, se restaura y la versión anterior queda como estaba;
  si el PC se apaga en plena actualización, Configuración ofrece «Reparar». «Volver a la anterior» deshace la
  última actualización con esa copia.
- Nuevo: en lugar de la lista de cambios de git, Configuración enseña las notas de la versión nueva y el
  avance de la descarga.
- Cambiado: `actualizar_desde_github.bat` hace lo mismo sin Git (`/si`, `/volver`), instala las dependencias
  con el mismo Python que usa `lanzar_scopepower.bat` y acepta un ZIP ya descargado, arrastrándolo encima,
  para un PC sin Internet. La opción `/master` ya no existía; `datos\version_anterior.txt` deja de usarse.
- Para quien tenga la 1.5.1 o anterior: si la carpeta es un clon, la última actualización con Git trae ya el
  actualizador nuevo; si es una copia, basta descargar `actualizar_desde_github.bat` de la página de la
  release, ponerlo en la carpeta de ScopePower y hacer doble clic (ver INSTALACION.md).
- Los `.bat` salen siempre con finales de línea de Windows, también en el ZIP de GitHub.

## 1.5.1 · 2026-11-21

Lo principal: el QR de la consola ya abre la app aunque el móvil esté en otra Wi-Fi que el punto de acceso del PC.

- Arreglado: el QR de la consola se quedaba en blanco en el móvil cuando el PC tiene su propio punto de acceso
  (`[Red] punto_acceso`) y el móvil está en otra Wi-Fi, por ejemplo la de casa: el código era solo el de la
  primera dirección, la del punto de acceso, a la que el móvil no llega. Ahora, con dos redes, la consola pinta
  un QR de cada una, uno al lado del otro y con su dirección y su red debajo; el móvil abre el de la Wi-Fi en
  la que está. En Configuración > Conectar desde el móvil igual desde el propio PC, y desde un móvil sale el
  QR de la dirección por la que ha entrado, que es la que sirve a otro móvil de la misma Wi-Fi. El recuadro
  recuerda además que, al escribir la dirección a mano, hay que poner el `http://` del principio.

## 1.5.0 · 2026-11-21

Lo principal: entrar por primera vez es más fácil. La ventana de ScopePower enseña las direcciones para el
móvil con un código QR que se escanea con la cámara, ofrece abrir la app en el navegador del PC y avisa si el
cortafuegos de Windows no va a dejar entrar al móvil.

- Nuevo: al arrancar, la consola de ScopePower ya no es solo una lista de mensajes. Cuando el servidor está
  listo enseña un recuadro con las direcciones para el móvil o la tablet y un código QR de la primera: basta
  apuntar la cámara del móvil para abrir la app. El recuadro se repite al minuto y luego cada 5 minutos hasta
  que se conecta alguien, y entonces dice desde qué dispositivo. La dirección queda también en el título de la
  ventana, que se ve en la barra de tareas.
- Nuevo: la consola pregunta durante 15 s si se abre ScopePower en el navegador de ese PC; solo se abre si se
  pulsa S (opción `[Red] preguntar_navegador`). No pregunta cuando ya se abre solo el asistente de la primera vez.
- Nuevo: aviso del cortafuegos de Windows, en la consola y en Configuración > Conectar desde el móvil, cuando
  el móvil no va a poder entrar: Python bloqueado (se pulsó «Cancelar» cuando Windows preguntó), sin permiso
  para el puerto 5000 o con la red como «Pública». Se arregla con un doble clic en
  `herramientas\abrir_cortafuegos.bat`, que crea la regla del instalador y quita los bloqueos de Python.
- Nuevo: el QR de la dirección también en Configuración > Conectar desde el móvil, para enseñárselo a otro móvil.
- Nuevo: en los PC instalados con `instalar_scopepower.bat`, la app crea una vez en el escritorio el acceso
  directo «ScopePower en el navegador» (si se borra, no vuelve a aparecer).
- Dependencia nueva: `segno` (dibuja el QR, Python puro). «Actualizar desde GitHub» la instala sola; si falta,
  todo sale igual sin el código.

## 1.4.0 · 2026-11-20

Lo principal: la guía «¿Qué quieres hacer hoy?», que lleva de la mano en el cielo profundo, el Sol, la Luna,
el paisaje, el enfoque, las fotos de calibración y la galería; Cámara, Apilado y el editor con pestañas y el
editor agrupado por temas; cuentagotas de color selectivo; darks por temperatura con aviso cuando el sensor se
aleja; avisos de estrellas alargadas y de trípode desnivelado; y arreglos del procesado (manchas y cuadros
junto a las estrellas), de config.ini, del lanzador con espacios en la ruta y del aparcado en ecuatorial.

- Arreglado: las estrellas brillantes salían dentro de un marco cuadrado más claro, y en la vista previa (que va
  a media resolución) casi todas las estrellas con color llevaban un cuadro naranja, azul o gris alrededor
  (mosaico del 19-nov). Eran dos cosas del procesado. La reducción de ruido quitaba como «hueco de ruido» el
  final del anillo oscuro que rodea a una estrella muy brillante, y lo que quedaba era el borde cuadrado de sus
  filtros: ahora un hueco hondo se conserva entero. Y la máscara de las estrellas se ensanchaba con un cuadrado,
  así que el color único de cada estrella y su saturación se pintaban en un cuadro: ahora se ensancha con un
  disco y queda un halo redondo.
- Arreglado: config.ini se rompía si dos ajustes se guardaban a la vez (el 19-nov, la exposición desde
  Configuración y el asentamiento de la montura en el mismo segundo): quedó una clave `voz` repetida en
  [PuestaEnEstacion] y casi todas las pantallas daban error hasta arreglarlo a mano. Ahora todo lo que guarda
  config.ini (y secretos.ini) pasa por `config_ini.py`: un solo cerrojo para toda la app y guardado atómico (un
  temporal que sustituye al bueno de una vez), así que el fichero siempre está entero. Si llega uno ya roto de
  antes, la app lo lee igual y al arrancar lo limpia, dejando una copia `config.ini.roto-<fecha>` al lado.
- Arreglado: tras enfocar con el modo en vivo en la guía, el centrado del GoTo fallaba con «la cámara está en
  uso por el modo en vivo». «Hecho, siguiente» para ahora el vivo y espera a que la cámara vuelva a la app, y el
  centrado tras un GoTo también lo para si sigue en marcha (salvo si está grabando un vídeo).
- Aparcar una montura ecuatorial (también la AZ-GTi en modo EQ) usa el Park del driver, que la deja en su
  posición de inicio (contrapesos abajo, mirando al polo); antes la llevaba al horizonte norte como a una
  altacimutal. Sin Park en el driver, para el seguimiento y avisa de llevarla a casa a mano. Si está aparcada,
  se desaparca al conectar, al pulsar «Seguir observando» y antes de un GoTo.
- Arreglado: ScopePower no arrancaba si el nombre del usuario de Windows tiene un espacio
  («C:\Users\Nombre Apellido»). El lanzador cortaba la ruta de Python en el espacio y salía con el
  código 9009 («no se reconoce como un comando interno o externo»). Lo mismo en `simular_carga.bat`.
- Guía «¿Qué quieres hacer hoy?», cielo profundo: el mosaico y varios objetos en la noche se preparan y se
  arrancan desde la propia guía. Con mosaico hay un paso nuevo con la rejilla dibujada a escala (cada tesela y,
  encima, el tamaño del objeto), que propone la más pequeña que lo cubre y dice cuánto cubre y cuánto tarda; al
  final, «Empezar mosaico». Con «Varios en la noche» se tocan los objetos y entran en el plan de la noche como
  prioritarios; lo que el plan ya tenía pendiente de otras noches sigue detrás. El último paso enseña el programa
  de la noche y arranca el plan. En los dos casos se salta el paso de apuntar, porque el mosaico y el plan van
  ellos a cada sitio y lo centran.
- Guía, exposición: en una montura altacimutal el máximo recomendado sale ahora del giro del campo donde está
  el objeto en ese momento (latitud, altura, acimut y tamaño del sensor): unos 16 s al sur a 50° de altura,
  30 s hacia el este o el oeste. Es una orientación; cerca del cénit sigue mandando el aviso de la deriva.
- Guía «¿Qué quieres hacer hoy?»: enfocar y las fotos de calibración también van guiados, y la galería enseña
  las últimas fotos. Enfocar ofrece a qué apuntar según la hora (de noche una estrella brillante, a la que va y
  centra sola; de día el Sol con filtro, la Luna o un detalle lejano), abre Cámara con el modo enfoque y al
  volver deja apuntada la hora del enfoque. Fotos de calibración fija primero la exposición y la ganancia, dice
  qué darks hay para ellas y a qué temperatura frente a la del sensor, los hace si faltan y lleva a la pantalla
  de los flats. La galería enseña las cuatro últimas fotos en pequeño (unos 30 kB cada una, por la wifi de
  campo); cada una lleva a su editor si se puede volver a revelar.
- Inicio: con la montura en modo ecuatorial, el botón «Alineación automática» pasa a llamarse «Alineación y puesta
  en estación», porque esa pantalla lleva también el asistente del eje polar y desde el inicio no se adivinaba.
- Cámara: disparador encima de la foto. En el móvil el botón «Hacer foto» quedaba debajo de la foto y había que
  mover el scroll; ahora, cuando ese botón no está a la vista (en el móvil, o con otra pestaña abierta), sale un
  botón redondo abajo y en el centro de la foto que hace lo mismo. Con una foto o el modo continuo en marcha, la
  para.
- Guía «¿Qué quieres hacer hoy?»: el Sol, la Luna y el paisaje también van guiados paso a paso. El Sol empieza
  por confirmar el filtro solar y no deja seguir sin ello. Para el Sol y la Luna la app hace lo que de noche hace
  el plate solving: va al astro, hace una foto, busca el disco, sincroniza la montura con él y lo centra; si no
  lo encuentra, manda a centrarlo a mano en Cámara con la banda de la guía. Después, el enfoque con el borde del
  disco, elegir entre fotos, vídeo o timelapse, y Cámara abierta en la pestaña de lo elegido. El paisaje se
  encuadra con el pad y no necesita la montura conectada.
- Filtro solar: el PC recuerda la confirmación cuatro horas y, sin ella, no hace fotos, vídeo en vivo, continuo ni
  timelapse del Sol (antes solo lo comprobaba el navegador). Confirmado una vez, en el aviso del GoTo, en la
  guía o en Cámara, no se vuelve a preguntar en las otras pantallas.
- Guía: la primera tarjeta del menú, la de lo que toca a esa hora, usa un recorte apaisado propio y el Sol se ve
  entero.
- Inicio: cada botón del menú lleva de fondo una foto (galaxias, nebulosas, cúmulos, la Luna, el Sol), con un
  velo del color del tema para que el texto se lea. La franja «¿Qué quieres hacer hoy?» es más alta y enseña
  la galaxia de Andrómeda entera, tumbada a lo largo y con el núcleo a la vista.
- Inicio: botón principal «¿Qué quieres hacer hoy?». Abre un menú de tarjetas con foto (cielo profundo, Luna,
  Sol, paisaje, enfocar, fotos de calibración y galería), ordenadas según sea de día o de noche, y lleva de la
  mano hasta dejarlo todo a un toque de «Empezar». Cielo profundo va guiado paso a paso, con un semáforo por
  comprobación: equipo conectado y disco, alineación, objeto (los mejores de ahora, buscador o el planetario;
  si no cabe en el campo propone mosaico), exposición con el margen recomendado para la montura, darks y flats
  (hace los darks allí mismo si faltan o quedan lejos de la temperatura del sensor), enfoque con una estrella
  brillante, GoTo con centrado y, al final, Apilado abierto con «Empezar» resaltado. Lo que se hace a mano
  (alinear, enfocar) se hace en su pantalla de siempre, con una banda arriba que devuelve a la guía con
  «Hecho, siguiente». La guía recuerda lo hecho en la noche y se puede dejar y retomar. Las demás actividades
  abren su pantalla ya preparada (el Sol, tras confirmar el filtro solar).
- Editor de la galería: panel nuevo «Color selectivo» con un cuentagotas. Se pulsa, se toca un color en la
  foto y se cambia la saturación solo de ese color y de sus tonos vecinos (1 lo deja igual, 0 lo deja gris),
  con la anchura del rango a elegir y «Ver la selección» para ver qué entra. Hasta 4 colores por foto, al
  instante en el dispositivo y guardados con la foto. El rango cae suavemente y los colores mucho más apagados
  que el tocado no entran, así el fondo del cielo no se tiñe. Con las estrellas aparte solo cambia el objeto.
- Cámara, Apilado y el editor de fotos: los paneles de controles dejan de ser tarjetas plegables una debajo
  de otra y pasan a pestañas. Una fila de botones encima de la columna abre cada panel con un toque y se ve
  uno solo, con la foto siempre a la vista; si el panel no cabe en el alto de la pantalla, el scroll es solo
  el suyo y las pestañas no se mueven. La pestaña abierta se recuerda. Un punto en la pestaña avisa de que
  su panel está haciendo algo (modo día, timelapse, plan de la noche, mosaico). Desaparecen las flechas de
  reordenar. En la tablet en vertical, el final de la columna ya no queda debajo de la barra inferior.
- Las explicaciones de los controles de Cámara, Apilado y el editor quedan plegadas: junto al nombre de cada
  control hay un botón ⓘ que despliega la suya. Los paneles quedan mucho más cortos (el de procesado del
  editor, de 1200 a 900 px). Lo que cuenta qué está pasando ahora (exposición, ganancia, estados) sigue a
  la vista.
- Editor de fotos agrupado por temas: cinco pestañas (Luz, Color, Detalle, Estrellas y Encuadre) en lugar de
  siete paneles, con cada control en un único sitio. Todo el estirado está en Luz, también el de las estrellas
  cuando están separadas, junto con el estilo, el preset y las curvas por puntos. Lo que casi nunca se toca
  (STF clásico, curva del fondo, aplanar el fondo, verde y color único en las estrellas, recorte de bordes) va
  plegado en el «Más ajustes» de su pestaña, que avisa («en uso») si algo de dentro no está en su valor de serie.
  El estilo se elige con tres botones (Natural, Equilibrado, Intenso) y una flecha devuelve los deslizadores a
  los valores del estilo. Con el STF clásico o con las estrellas separadas, lo que deja de actuar se apaga a la
  vista en vez de desaparecer.
- Apilado, «Procesado de la vista previa»: los controles van en los mismos grupos que el editor (Luz, Color,
  Detalle, Encuadre), con el brillo, la temperatura y el verde a la vista en su grupo y un único «Más ajustes»
  para lo que casi nunca se toca. El estilo se elige con los mismos tres botones. «Aplicar a la vista previa»
  queda siempre visible al pie del panel, sin bajar hasta el final.
- Cámara, Apilado y el editor: la fila de pestañas sube a la altura del título de la página, con su borde
  inferior alineado con el de la cabecera, y el panel empieza a la misma altura que la foto: el panel gana
  el alto de la cabecera. El título y sus botones (Galería en el editor; Pausar, Detener y Reiniciar en
  Apilado) quedan encima de la foto.
- Galería y planetario públicos: botón arriba a la derecha que lleva a la página principal del hosting
  (en inglés, a su versión `en/`).
- Galería pública: al compartir una foto por WhatsApp o Telegram sale su vista previa, con la imagen, el
  nombre del objeto, el tipo, la fecha, la integración y el autor. Cada foto tiene su página
  (`f/<id>.html`), que escribe el endpoint (`hosting/publicar.php`, versión 4) a partir de la plantilla
  `foto.html`, y que lleva enseguida a la galería con la foto abierta. «Compartir» y «Enlace público»
  dan esa dirección; el enlace de la galería entera enseña la foto más reciente. Nueva clave
  `url_galeria` en `publicar_config.php`.
- Enfoque con la Bahtinov, afinado con las fotos reales de Altair del 5-nov (con nubes): con la máscara
  real las rayas finas salen de 36 px afuera y ahí se miden y se ven, con un blanco propio, así que ahora
  se ve la cruz afilada. Antes no se encontraba la cruz en esas fotos. Con nubes, un píxel caliente ya no
  se toma por la estrella (la estrella tiene luz en los tres colores, él solo en uno), se avisa «no se ve
  ninguna estrella» y no se aprende nada; unas estrellas sueltas ya no arman una cruz falsa.
- Arreglado: «En vivo» de noche pedía confirmar el filtro solar si el último objetivo de día era el Sol.
  Y con el modo continuo en marcha daba error: ahora para el continuo y entra en vivo al acabar la foto.
- Arreglado: con un color sin luz medible, el estado del enfoque llevaba un NaN que no es JSON válido y la
  página dejaba de actualizar el estado sin avisar. Ahora esa anchura simplemente no se envía.
- La ayuda del enfoque en Cámara pasa de un párrafo largo a un plegable «Cómo se enfoca», con letra mayor
  y solo los pasos del modo en que se está (noche o día).
- Biblioteca de darks por temperatura: hacer un dark nuevo ya no borra el de otra temperatura (solo sustituye
  al de su mismo grado) y cada foto usa el más cercano a la temperatura del sensor al descargarla. Si el más
  cercano queda a 5 °C o más, se avisa. La temperatura de cada foto y la del dark usado quedan en su FITS, y
  la del dark es ahora la media de sus tomas. Los darks que ya tienes siguen valiendo.
- Aviso cuando el sensor se aleja del dark durante la sesión: a 5 °C o más de diferencia la voz lo dice una
  vez («conviene hacer darks a esta temperatura») y aparece un chip «dark N °C» en la cabecera de todas las
  pantallas, que lleva a hacer darks. Se apaga (y lo dice) cuando vuelve a haber un dark cercano, y deja de
  verse si en 15 minutos no llegan fotos.
- Voz sin sonido: si Windows se queda sin salida de audio (altavoz apagado o desconectado), el botón de la voz
  pasa a «Sin sonido» con el motivo, y Configuración dice desde cuándo y cuántos avisos se han perdido. El log
  lo cuenta una vez al empezar y otra al volver, en vez de dos líneas por aviso. Se sigue intentando con cada
  aviso y vuelve a hablar en cuanto hay sonido; mientras tanto el móvil lee lo que el PC no puede decir.
- Tras los darks y los flats, la voz y la web piden «Quita la tapa del telescopio antes de hacer fotos», también
  si los darks fallan o se cancelan.
- Aviso de estrellas alargadas en el apilado: de cada foto se mide, además de la anchura, cuánto más largas que
  anchas salen las estrellas. Si las últimas fotos salen alargadas es que la montura deriva dentro de cada
  exposición, cosa que el alineado no arregla: Apilado lo marca y la voz lo dice, con la exposición más corta
  que lo dejaría en casi nada. Salió de la Nebulosa Creciente del 7-nov (61 × 20 s a 73° de altura, 6 px de
  deriva en acimut en cada foto), que se apiló entera sin que nada avisara.
- Desnivel del trípode: al terminar la alineación automática, en una montura altacimutal, se dice cuánto se
  aparta de la vertical el eje de acimut y hacia qué lado cae, medido con las mismas fotos resueltas. A partir
  de 1° se avisa, porque SynScan sigue el cielo como si estuviera nivelado y por encima de unos 70° de altura
  la montura deriva.
- Arreglado: manchas oscuras de color alrededor de las estrellas al procesar (se veían en el cielo de la Nebulosa
  de la Hélice del 13-nov). La reducción de ruido dejaba sin tocar el ruido de color hasta unos 20 px alrededor
  de cada estrella y la saturación lo volvía manchas. Ahora junto a una estrella suelta el color sigue la forma y
  el color de la propia estrella, y en las nebulosas se conserva como antes. Con los mismos ajustes, alguna
  nebulosa puede salir un poco menos roja: antes el ruido de color, al pasar por el SCNR, la teñía algo de rojo.
- Arreglado: zonas oscuras de 20-40 px por todo el cielo con la reducción de ruido baja (Hélice del 13-nov con
  ruido 0,25 y una curva con el negro subido). El relleno de los huecos del cielo iba en proporción a la
  reducción de ruido y solo existía con «estrellas aparte»: ahora el cielo se limpia del todo desde 0,25 (el
  deslizador sigue graduando el grano fino) y también en la foto normal, a la escala del moteado. Los huecos
  hondos no se rellenan, para no borrar nebulosas oscuras como las de la Trompa de Elefante.
- Puesta en estación: si la primera medición pasa de 1°, al bajar de 30′ el asistente propone por pantalla y
  por voz «Repetir la medición» (el botón pasa a ser el principal) y, hasta repetirla, no da la montura por
  puesta en estación aunque la estimación entre en la tolerancia. Tras corregir grados la estimación del
  ajuste se desvía ~1 % de lo corregido: la primera noche de campo (16-nov) bajó de 11° a 4,7′ estimados y la
  nueva medición dio 7,8′.

## 1.3.0 · 2026-11-04

Lo principal: la Luna anotada, vídeo con apilado de los mejores fotogramas, revelado y editor de día,
manchas del Sol con Número de Wolf, limbo y diámetro del disco, ayudas al enfoque (Bahtinov con cruceta
virtual, enfoque sin máscara y del Sol y la Luna), estrellas aparte con StarNet2, galería y planetario
públicos, fotos sobre el planetario, configurador de mosaicos y asistente de puesta en estación.

- Galería pública (núcleo, sin interfaz todavía): `publicar.py` prepara una copia estática de las fotos
  marcadas como publicadas (JPG reducido, miniatura, versión para el planetario y JSON por lista blanca,
  sin latitud ni longitud) y la sube por una cola persistente a un hosting propio mediante
  `hosting/publicar.php` con clave (`publicar_clave` en `secretos.ini`, sección `[Publicar]` en
  `config.ini`). Pensado para la red lenta del campo: un fichero cada vez, reintentos y sin bloquear nada.
  Instalación en `hosting/LEEME.md`; prueba `herramientas/probar_publicar.py`.
- Galería: botón con un globo en cada foto (y en el visor) para publicarla o retirarla de la galería
  pública; chip «Públicas» en el filtro; en la cabecera, enlace a la galería pública, compartir su
  dirección y una píldora con el estado de la subida (pendientes, sin red, clave rechazada) que al
  pulsarla sincroniza. Borrar una foto publicada la retira también del hosting.
- Visor de la galería pública (`templates/publico`, `static/publico`): página estática en español e inglés
  con los chips por tipo, el orden por fecha, objeto o nota, la foto a 1600 px con sus datos (integración,
  coordenadas, nota, autor), enlace a cada foto (`#id`), compartir y descargar, tema noche u oscuro.
  ScopePower la sube sola junto a lo común (`_comun/<versión>/`: traducciones, CSS, JS, logo).
  Interruptor «Anotaciones» sobre la foto, como en la app: objetos del campo, accidentes de la Luna o
  manchas del Sol, con los datos ya calculados (`<id>_anotaciones.json`; publicar no lanza ASTAP).
  Del Sol también salen el tamaño de cada grupo y, con el filtro Sol, las gráficas del Número de Wolf
  y del diámetro con la órbita de la Tierra, con todas las medidas (de las fotos sin publicar sale el
  número y la fecha, no la foto).
- Visor de la galería: los botones de la foto ya no se pisan entre sí ni con la barra del Número de Wolf, en el PC ni en el móvil.
- Luna anotada: salen primero los accidentes que se reconocen en la foto. Una lista de destacados (Tycho, Copernicus, Plato, Clavius,
  Kepler, Aristarchus y unos cuarenta más, con los montes principales) y los alunizajes se colocan antes que lagos, bahías y pantanos, sin que los
  quite el tamaño mínimo; los cráteres aplastados contra el limbo y los de noche pierden prioridad, y el nombre de un mar busca otro sitio
  en vez de pisar un destacado. Textos un punto más pequeños y etiquetas más ajustadas: a 900 px de ancho, 63 nombres en vez de
  55 en una foto real. Arreglado: los nombres de montes, rimas, dorsos y alunizajes no llegaban a salir nunca.
- Luna anotada: los seis alunizajes del Apolo con su nombre (la UAI solo da nombre de estación al 11, que antes salía como Statio
  Tranquillitatis) y, si queda sitio, Luna 9, Luna 17 y los cinco Surveyor. También en la galería pública.
- Luna anotada: un nombre que no cabe prueba con la letra algo menor (hasta 9,5 px) antes de quedarse fuera.
- Luna anotada: leyenda pequeña con qué es cada color (mares, cráteres, montes, rimas, dorsos, alunizajes y lo que está de noche). Solo
  salen las familias que hay en la foto y va en un lateral, sin tapar el disco si se puede ni la firma. La galería pública recibe también el
  dato que le faltaba para reservar el sitio de los destacados: sale igual que en la app.
- Galería pública, endpoint endurecido (`hosting/publicar.php`, versión 3): un nombre registrado desde la app solo
  escribe `.jpg` y `.json` en su carpeta, y cada fichero se comprueba al llegar (JPEG real de hasta 1700 px; JSON
  que parsea, con solo las claves que escribe la app, tipo de objeto de la lista de la app, hasta 1000 fotos); lo
  compartido (`_comun/`, con el visor) y el `.htaccess` solo los sube el dueño del hosting (claves de
  `publicar_config.php`), y las páginas de cada galería las coloca el propio endpoint desde `_comun`. Así nadie
  puede meter código en las galerías de los demás ni colgar HTML propio bajo el dominio. Las páginas del visor son
  genéricas (título, autor y contacto los pone el JS desde `galeria.json`); la app da por bueno el 403 de lo común
  cuando no es el dueño. Cada foto publicada lleva las coordenadas del objeto (salvo las del Sol y la Luna) y las de
  tipo Paisaje no se publican: el endpoint rechaza el índice si no, y la app avisa al pulsar el globo en vez de
  encolarla. Aviso de uso en Configuración y «Informar de un problema» en el pie del visor con el correo de
  `contacto` de `publicar_config.php`. Documentado en `hosting/LEEME.md`.
- Configuración > Galería pública: activar, dirección del hosting, nombre en la dirección, autor que se
  enseña, posición del observatorio en el planetario público, clave del endpoint (con «Generar»),
  «Probar conexión» y «Sincronizar ahora»; sin editar `config.ini` ni `secretos.ini`.
- Planetario público: el cielo con las fotos publicadas pintadas a su huella real, con el mismo motor y
  la misma capa que el planetario de la app (`capa_fotos.js`), observador redondeado (o genérico), hora
  del navegador, paisaje, transparencia, tocar una foto para ver cuál es y «Ver en el cielo» desde la
  galería. El motor (6,6 MB) se sube una vez por hosting; los ficheros grandes van en trozos de 1 MB
  (el límite de subida de 2 MB de PHP dejaba fuera el catálogo de objetos).
- Galería pública en scopepower.es sin instalar nada: de serie se publica ahí; basta activar, elegir un
  nombre libre y publicar. El nombre queda reservado en el primer uso con una clave que la app genera
  y guarda sola; el endpoint lleva cuotas por galería y totales, tope de altas por día y nombres
  reservados. Un hosting propio sigue siendo posible (`hosting/LEEME.md`).
- Número de Wolf: la gráfica de la galería da un punto por día (si hay varias fotos guardadas, la de
  conteo más alto, como el observador que se queda con la imagen más nítida) y aplica el k actual de
  `[Sol] factor_k` a toda la serie y a los conteos guardados, para que sea comparable con SILSO aunque
  k cambie después de guardar.
- Paneles plegables (Apilado, Cámara y editor): subir y bajar el panel son ahora flechas con palo, y
  plegar o desplegar es la «V» con fondo propio, separada por una raya. Antes los tres botones usaban
  la misma «V» y era fácil mover un panel queriendo plegarlo.
- Voz: nuevo interruptor en Apilado (Opciones) «Voz: callar los avisos de cada foto». Con él, el bucle
  del apilado en vivo deja de decir «empieza exposición», «exposición terminada» y «foto añadida» en
  cada vuelta, y solo se oye lo que no es rutina: mejor y peor foto, descartadas, referencia y errores.
  Se guarda en `[Voz] silenciar_bucle_apilado`.
- Mosaico: el sello y los datos del editor cuentan las fotos de todas las teselas. En el FITS del
  mosaico NSTACK es por tesela y EXPTOT de todas, y el 2×2 del 1-nov salía como «50 × 80 s» en vez
  de «200 × 20 s».
- Coordenadas: el formateador de RA/Dec del servidor (cabeceras FITS, JSON de la galería, GoTo) acarrea el
  redondeo de los segundos a los minutos y a las horas o grados: 59,97″ ya no sale como «60.0». El
  nombre «Campo 2h42m +60°60′» del mosaico del 1-nov venía del redondeo del planetario, corregido esa
  misma mañana; la foto guardada se puede renombrar desde el editor.
- Revelado: el modelo de fondo de «quitar gradiente» es ahora un polinomio de 2º grado más el residuo
  suavizado, evaluado píxel a píxel. La media gaussiana con borde replicado se quedaba corta en las dos
  celdas exteriores y en el mosaico del 1-nov dejaba una franja 5 ADU más clara en el 20 % superior,
  que sin estrellas se veía blanquecina; ahora el fondo queda plano a menos de 1 ADU. En fotos sin
  gradiente el resultado no cambia.
- Revelado: «quitar gradiente» ya no se queda corto en los bordes ni se lleva las nebulosas grandes. La
  malla de fondo se extrapola linealmente un anillo de celdas antes de suavizarla y reescalarla (con el
  borde replicado la rampa se aplanaba en las dos celdas exteriores) y la máscara de estrellas y objeto
  va sobre el fondo local, no sobre la mediana de toda la foto (en la capa sin estrellas de StarNet,
  con poco ruido y un gradiente marcado, descartaba enteras las celdas del borde alto). En el mosaico del
  1-nov quedaba una franja 5 ADU más clara en el 20 % superior, blanquecina al quitar las estrellas; ahora
  el fondo queda plano a menos de 1 ADU. Con nebulosas sintéticas, una de 300 ADU que llena media foto
  perdía 198 ADU y ahora 23. En fotos sin gradiente el resultado no cambia.
- Mosaico: el igualado de fondos entre teselas ajusta la pendiente común a los tres canales y solo el
  nivel por canal. Con una pendiente por canal, cada una se extrapolaba de los solapes a las esquinas con
  su propio error y el fondo cambiaba de color hacia los bordes (en el mosaico del 1-nov, un 2,2 % más
  rojo en las esquinas, que estirado salía como un cerco magenta); ahora queda en el 0,7 %, lo mismo que
  varía una tesela sola. Con las teselas aún en disco basta «Recombinar» para rehacer el mosaico.
- Planetario: las fotos de la galería sobre el cielo se enseñan a campo completo y sin firma: el
  planetario revela su propia versión del FITS (toda la zona útil del sensor, aunque el JPG se guardara
  con zoom) en segundo plano la primera vez, y mientras tanto pinta el JPG de la galería. Las fotos que
  nunca se habían resuelto (anteriores al 14-oct sin pasar por la galería anotada) se resuelven con ASTAP
  también en segundo plano y entran solas.
- Planetario: interruptor «Fotos» que pone las fotos de la galería (apilados y mosaicos con su posición,
  los guardados desde el 14-oct-2026 o ya resueltos por la galería anotada) sobre el cielo, cada una
  deformada a su huella real, con transparencia ajustable; sirve para ver qué está ya fotografiado y
  encajar el siguiente mosaico. Las imágenes se sirven reducidas (fondo_planetario.py).
- Mosaico: solape recomendado en el planetario y en el panel de Apilado, con un botón para aplicarlo: el
  que da la foto final más grande sin bajar del 12 % de solape real entre teselas vecinas (lo que necesita
  el igualado de fondos y unos minutos de arco de error de apuntado) ni dejar huecos dentro del rectángulo
  final; con el campo rotando deprisa (cerca del meridiano) pide más solape, y si sobra, menos. Leyenda
  de colores de las teselas en el configurador y en el panel Mosaico de Apilado.
- Mosaico: el configurador dibuja también el perímetro de la foto final (el mayor rectángulo cubierto por
  todas las teselas, lo que recorta la combinación) con su tamaño, para ver si algo se queda fuera y hacen
  falta más teselas; el giro de la cámara se da entre el mínimo y el máximo de todas las teselas; y los
  estados (hecha, en curso) del último mosaico ya no tiñen una rejilla nueva distinta.
- Mosaico: el configurador del planetario y el panel de Apilado enseñan las teselas como quedarán de
  verdad: cada una con su hora prevista y el giro de la cámara a esa hora (en la altacimutal cambia a
  lo largo del mosaico; previsto con 1° de error la noche del 1-nov-2026), el solape real entre vecinas
  con aviso si baja del 8 %, la duración y la hora de fin, y los contornos a escala de los objetos del
  catálogo que caen en el mosaico. Mientras se hace un mosaico el visor sigue a la tesela que se apila
  y enseña el mosaico entre teselas (antes se quedaba en el mosaico al combinarse la primera).
- Enfoque con máscara de Bahtinov en Cámara (interruptor «Enfoque: solo verde»). Con la máscara
  puesta, el recorte ampliado ya no enseña el verde solo, donde los picos de la máscara salían a
  trozos (la rejilla separa los colores y cada canal tiene su trozo). Ahora junta los tres colores
  y dibuja una cruceta virtual: las dos rayas de la X y, a trazos, por dónde tiene que pasar el pico
  central. Debajo, cuánto se aparta en píxeles, con una barra para ver hacia qué lado. Al centrarlo
  los trazos se ponen verdes y el PC dice «Bahtinov centrada». Al quitar la máscara sin tocar el
  enfoque, ScopePower aprende cuánto más anchos que el verde salen el rojo y el azul en el foco
  bueno, y las veces siguientes, sin máscara, dice «Enfocado» cuando vuelven a esa relación.
  Probado con una estrella simulada y, el 1-nov, con la cámara y la máscara reales en fotos sueltas.
  Al tocar el enfocador el tubo vibra y algún fotograma sale movido y sin cruz: eso ya no se toma
  por la máscara quitada (en vivo hacen falta 3 s seguidos sin la cruz) ni sirve para aprender
  (una estrella alargada no cuenta, y el texto dice «estrella movida»). Antes, en foto suelta, una
  sola foto movida tras centrar podía guardar un foco equivocado.
  Tras la prueba del 1-nov con Altair: el botón «En vivo» sale también de noche con el interruptor
  de enfoque encendido (antes solo en modo día, así que de noche no había vivo), con la ganancia de
  noche y hasta 2 s por fotograma. Con fotos sueltas el foco se aprende con 3 fotos, no con una.
  El recorte de la Bahtinov amplía menos (×2,5) y se revela con una curva más suave: las manchas
  brillantes del pico central ya no se hinchan en bolas blancas y las rayas se ven más finas.
- Arreglado: el apilado descartaba fotos de campos densos de la Vía Láctea que ASTAP no resolvía
  a la primera (una de M 11 el 29-oct), con un aviso rojo ilegible («Command … returned non-zero
  exit status 1») que se quedaba en la página toda la sesión. Ahora el alineado repite con más
  tolerancia, como ya hacía la galería, y acepta la solución solo si cuadra con la escala y la
  posición de la montura. Si aun así no resuelve, dice «ASTAP no resolvió el fotograma», y el
  aviso se borra en cuanto entra la foto siguiente.
- Arreglado: en los dithers pequeños la montura invertía el sentido de un eje y lo volvía a
  invertir en el paso siguiente, y a veces acababa haciendo un GoTo. El cielo se mueve mientras
  la montura mueve los ejes sin seguimiento, y el primer paso a veces no arranca. Ahora se descuenta
  lo que se ha ido el cielo, un paso al revés no basta para cambiar el sentido de un eje y hacen
  falta dos pasos sin moverse para volver al GoTo. Vale también para el guiado por el disco del Sol
  y la Luna. El log apunta cada paso, para ver con la montura real qué hace cada eje.
- Arreglado: el centrado tras el GoTo se rendía («la montura no mejora») cuando la app de la
  montura no aplicaba del todo el Sync de la primera vuelta, como pasó con SynScan Pro justo
  después de una alineación de varios puntos. Ahora comprueba que el Sync se ha tomado y, si la
  vuelta con Sync no mejora, prueba un movimiento corto antes de darse por vencido.
- Nota de cada apilado en la galería, para quedarse con las mejores fotos de cada objeto. Es la
  misma puntuación con que el apilado en vivo decide qué fotos entran (nitidez de las estrellas ×
  raíz del número de estrellas), medida sobre el FITS apilado. Sale en la tarjeta con el puesto
  entre las fotos del mismo objeto («mejor de 3», «3.ª de 3»); el orden «Objeto» pone la mejor
  primero dentro de cada objeto y el nuevo orden «Nota» va de la mejor a la peor. Los apilados
  guardados antes se puntúan con el botón «Puntuar N fotos».
- Planetario: las chinchetas de «Esta noche» ya no se pintan encima del paisaje; se esconden
  cuando el objeto queda detrás de los árboles o las colinas, como hace el motor con lo suyo. Y
  el Sol, la Luna y los planetas salen con su nombre en español (antes Sun, Mercury, Venus…),
  también en el panel y en el buscador, con su tipo (Planeta, Satélite, Planeta enano).
- Planetario con paisaje y brújula. El horizonte se dibuja con el paisaje Guéreins de Stellarium
  (el mismo que trae Touch-N-Stars), que tapa lo que queda por debajo y se tiñe de rojo en el modo
  noche; el interruptor «Paisaje» lo quita y el navegador lo recuerda. Abajo a la izquierda, una
  brújula con la aguja hacia donde mira el centro del mapa, su rumbo («NE 38,1°») y su altura.
  Todo va con la página, sin Internet.
- Vídeos en la galería con un visor fotograma a fotograma. Cada vídeo del Sol o de la Luna sale
  como una tarjeta más (miniatura, duración, tamaño y filtro «Vídeos») y abre un visor con barra,
  ±1/±10 fotogramas, teclado y reproducción a tiempo real, a cámara lenta o de uno en uno. Los
  fotogramas llegan como JPG pequeños, así que se recorre también con el wifi de campo. La primera
  vez se analiza el vídeo en el mini PC: nitidez de cada fotograma y los momentos en que algo cruza
  por delante (pájaros, aviones, nubes), con un círculo donde está. Con el vídeo del Sol del 25-oct
  sale el pájaro (750 veces el ruido) y otro lejano (60) sin falsas alarmas. Cualquier fotograma se
  guarda en la galería como una foto de día más, firmada y editable; desde el visor también se
  apila o se borra el vídeo, y los apilados llevan «Ver el vídeo».
- Enfoque de día: ayuda de la curva en V. Con el Sol del 25-oct se vio que cerca del foco el
  número se queda plano aunque se siga girando: el limbo es √(suelo² + desenfoque²) con un suelo
  de seeing y óptica de ~4,1 px, y entre 0,9 y 1,8 px de desenfoque apenas cambia 0,3 px. Ahora,
  al cruzar esa zona plana y subir claramente, el PC dice «te has pasado del foco, vuelve atrás»,
  la gráfica sombrea la zona y marca su centro (el foco bueno) y al volver dice «estás en la zona
  buena». La gráfica enseña los últimos 30 s con la escala centrada en el mínimo, y el número va
  con dos decimales y sin histéresis cerca del mejor. Probado con barridos simulados (sin falsas
  alarmas quieto en el foco, centro a ±0,2 s) y sobre el vídeo real del Sol del 25-oct.
- Cambiado: con «Separar las estrellas al guardar» (`[Procesado] estrellas_aparte`), el guardado
  del apilado termina con el JPG de siempre y la separación con StarNet2 y el reprocesado van
  después, en una cola propia en segundo plano (`cola_estrellas.py`): de una foto en una, por
  orden, con StarNet2 y el hilo de la cola a prioridad baja para que la captura y el apilado vayan
  primero. Antes el guardado no terminaba hasta el final: el plan de la noche y el mosaico se
  quedaban parados hasta 3 minutos por objeto y no se podía guardar otra foto mientras tanto. Si la
  foto se edita, se renombra o se borra antes de que llegue su turno, no se toca (las estrellas
  separadas quedan para el editor). Nunca hay dos StarNet2 a la vez: si el editor y la cola
  coinciden, uno espera al otro, y con el mismo apilado el segundo usa las capas del primero. Si se
  cierra ScopePower con fotos en la cola, se quedan con el JPG normal.
- Nuevo: tarjeta «Estrellas aparte» en Configuración. Comprueba si StarNet2 está en el PC y si
  arranca de verdad (lo lanza con `--version`, sin diálogos de Windows), y lo dice con su versión
  y su ruta. Con StarNet2 funcionando se puede activar «Separar las estrellas al guardar el apilado
  en la galería» (`[Procesado] estrellas_aparte`, hasta ahora solo en `config.ini`). Si falta o no
  arranca, explica cómo instalarlo y el Visual C++ que necesita, con botones para abrir las dos
  descargas en el navegador del PC donde corre ScopePower, y deja escribir su carpeta
  (`[General] ruta_starnet`). ScopePower no descarga ni instala StarNet2: su licencia no permite
  redistribuirlo y el instalador pide administrador.
- Nuevo: «Anterior» en el editor de la galería, junto a «Original» y «Reprocesada»: la vista
  previa tal como estaba antes del último cambio, para comparar cada cambio con el anterior y no
  solo con la foto del apilado. Arrastrar un deslizador cuenta como un solo cambio (se da por
  terminado a los 0,8 s sin moverlo), y una vista previa del mini PC que llega después, como otro.
- Cambiado: al guardar en la galería, el editor ya no recarga la página. Se sigue editando con la
  misma vista previa y el mismo «Anterior», y el botón queda listo para volver a guardar. Si el
  mini PC deja de contestar mientras guarda (por ejemplo, al reiniciarlo), el botón se libera
  pasados 30 s en vez de quedarse esperando.
- Cambiado: el deslizador «Tamaño de las estrellas» del editor (estrellas aparte) reduce las
  estrellas en vez de apagarlas. Antes multiplicaba la capa por un factor, es decir, una
  transparencia: las mismas estrellas, del mismo tamaño, más tenues. Ahora se hace un catálogo
  de la capa (posición, anchura y color de cada estrella, `procesado.catalogo_estrellas`) y
  cada estrella se vuelve a pintar como una campana de Gauss con su pico y su color y la
  anchura multiplicada por el tamaño, la misma proporción para todas: las brillantes siguen
  siendo mayores que las débiles, y ninguna baja de medio píxel ni desaparece por quedarse
  entre píxeles (suelo suave). Por debajo del 25 % pierden luz todas por igual, hasta
  desaparecer al 0 %; entre el 100 y el 85 % la capa original y la pintada se funden. El
  servidor manda el catálogo con la vista previa (8 bytes por estrella) y el navegador pinta
  igual que el servidor (a ±1 nivel). Antes se probó a encoger el perfil de la propia capa:
  las estrellas brillantes, de cima plana, quedaban como discos con un anillo oscuro dentro
  (M 27 en el mini PC). Arreglado de paso: el guardado con estrellas aparte fallaba en las
  fotos sin la zona útil en la cabecera (apilados anteriores a octubre), porque cada capa se
  recortaba por su cuenta.
- Nuevo: estirado y curvas propios de las estrellas en el panel «Estrellas aparte». Hasta ahora
  las estrellas se estiraban con la misma curva que el objeto. «Intensidad de las estrellas»
  multiplica su luz antes de la curva (×1/4 a ×4: más o menos estrellas y más o menos brillantes
  sin tocar la nebulosa ni el fondo) y «Compresión de los núcleos» sube el blanco de su curva
  hacia el máximo, así los núcleos de las brillantes dejan de cortarse en su tope y conservan el
  perfil y el color hasta el centro (en M 27, la cima plana pasa de 283 a 6 píxeles con 0,7).
  «Curvas de las estrellas» es un segundo editor de curvas (RGB, R, G y B) que actúa solo sobre
  la capa de estrellas antes de juntarla con el objeto, al instante en el navegador; las curvas
  del panel Curvas siguen actuando sobre la foto entera. La saturación propia de las estrellas
  ya existía (panel Procesado). Se guardan con la foto y en los presets.
- Arreglado: si a StarNet2 le falta el Visual C++ de Microsoft (MSVCP140.dll, que su instalador no
  trae; pasó en el mini PC de campo), Windows abría un diálogo de error y la separación de estrellas
  se quedaba parada hasta que alguien pulsara Aceptar, algo imposible con la tablet como única
  pantalla. Ahora StarNet2 se lanza sin diálogos de Windows y el panel «Estrellas aparte» dice qué
  falta y dónde descargarlo (`vc_redist.x64.exe`); también avisa si el procesador no tiene las
  instrucciones que usa.
- Arreglado: borbotones oscuros en el fondo con las estrellas aparte. El contraste local (CLAHE)
  realzaba en el cielo sin estrellas el ruido de escala media y lo dejaba en manchas oscuras de
  10 a 30 píxeles (M 27 con contraste 0,7). Con las estrellas aparte ahora solo actúa donde hay
  señal, a partir de 3 sigmas del cielo: el moteado del fondo baja de 0,0102 a 0,0067 y la
  nebulosa recibe el mismo contraste que antes.
- Arreglado: al reducir las estrellas aparecían estrellas inventadas alrededor de las brillantes
  (M 17: un anillo de ocho bolas naranjas). Eran estrellas débiles reales sobre el halo de la
  brillante, pero el catálogo medía su pico, su anchura y su color con la luz del halo debajo, y
  las pintaba grandes y del color de la brillante. Ahora el catálogo va en dos pasadas: mide las
  estrellas grandes, modela su halo con la mediana por anillos, lo resta y mide las demás en lo
  que queda. Las débiles salen con su anchura (1,5 px frente a 4-6 px) y su color, y el catálogo
  tarda 1,5 s en una foto de 1 470 px.
- Cambiado: al reducir, las estrellas brillantes conservan la cima. El estirado corta su núcleo
  en el tope y por eso tienen el centro claro y el color en el halo; repintadas como una campana
  de un solo color salían como bolas pintadas, apagadas y más anchas. Ahora el catálogo mide de
  cada una la cima cortada: su sobreexposición, la anchura de verdad de la campana y el color de
  los píxeles sin cortar. Se pinta igual que sale del estirado: el color por la sobreexposición,
  recortado a 1 canal a canal, y la cima encoge con la estrella. Las débiles no cambian. El
  catálogo pasa a 10 bytes por estrella en la vista previa (60 KB en M 17), y el navegador pinta
  igual que el servidor (1 nivel como mucho).
- Arreglado: una estrella brillante con huecos en la cima cortada (0,93 entre zonas de 0,99) se
  partía en dos en el catálogo y al reducir salía al lado una estrella inventada, oliva y grande,
  rodeada de otras naranjas (M 17 en la vista previa del mini PC). Ahora todo lo que pasa de 0,9 y
  está conectado es la cima de una sola estrella.
- Arreglado: con las estrellas aparte salía una sombra oscura alrededor del objeto, dentro de un
  resplandor gris, más fuerte cuanto más reducción de ruido (M 27). El suavizado del fondo sin
  estrellas rellena los huecos del cielo comparando con su media a gran escala, y esa media se
  llevaba también la luz y el color de la nebulosa: el cielo de alrededor se levantaba (+6 % a
  120 px con ruido 0,65) y se teñía, y entre ese resplandor y el borde de la nebulosa quedaba la
  sombra. Ahora la media se mide solo con el cielo (lo que no pasa de 3 sigmas del fondo).
- Nuevo: «Halo de las estrellas» (⚡) en el panel «Estrellas aparte»: la forma de las estrellas
  reducidas. Con 0 se pintan como una campana de Gauss, como hasta ahora, y en fotos como M 27, cuyas
  estrellas ya son casi gaussianas y pocas llegan a cortarse en su tope, quedaban como bolitas. Con
  más valor se pintan con un perfil de Moffat de la misma anchura a media altura: núcleo más picudo
  y un halo que se apaga despacio, como las estrellas de un telescopio. Por defecto 0,75 (beta 2:
  al 5 % del pico llegan a 2,9 medias alturas, frente a 2,1 la gaussiana). Al instante en el
  navegador, que pinta igual que el servidor (1 nivel como mucho), y se guarda con la foto y en
  los presets; las fotos y presets anteriores toman el 0,75.
- Cambiado: «Un solo color por estrella» en la capa de estrellas aparte reparte el color en
  1,5 px en vez de 4. Con 4 px, en campos densos como M 17 se mezclaba el color de estrellas
  vecinas y la variedad de colores bajaba un 17 %; ahora, un 6 %.
- Nuevo: estrellas aparte en el editor de la galería (prototipo). Con StarNet2 instalado (el
  programa de Mikita Misiura, https://starnetastro.com/, aparte y con su propia licencia, como
  ASTAP; `[General] ruta_starnet`), el panel «Estrellas aparte» separa el apilado en objeto y
  estrellas (una vez por foto, varios minutos; la pareja queda en `static/fotos/capas/` y sigue a
  la foto al renombrarla o borrarla) y los procesa por separado: el objeto se estira y se limpia
  sin que las estrellas estorben, con el color y los huecos del fondo suavizados a gran escala
  (`procesado.suavizar_fondo_sin_estrellas`: el moteado que aparece al quitar las estrellas), y las
  estrellas se estiran con la misma curva del detalle que les habría dado el multiescala, con su
  color y sin saturar. Se vuelven a juntar con una pantalla (screen) y el deslizador «Tamaño de las
  estrellas» (0 = sin estrellas, 100 = como salieron) se aplica al instante en el navegador, como
  el color y las curvas. Con `[Procesado] estrellas_aparte = true` se hace también al guardar un
  apilado en la galería. Medido con la Pacman real: el moteado de color del fondo a 32 px baja de
  1,06 a 0,51; StarNet2 tarda 222 s la foto completa de la Saturn-C en un PC de sobremesa solo con
  CPU (55 s a la mitad). DeepSNR, del mismo autor, se probó y se descartó (pensado para cámaras
  mono; con la Saturn-C deja manchas). Módulo `estrellas_aparte.py`, prueba
  `herramientas/probar_estrellas_aparte.py` (sin StarNet2: su licencia no permite usar sus salidas
  como datos de prueba).
- Nuevo: el tamaño de cada grupo de manchas del Sol, en kilómetros y en Tierras («134.000 km · 10,5
  Tierras», de punta a punta), en una lista de grupos del visor con sus manchas, sus coordenadas y
  su área; la lista va a la derecha de la foto si cabe y, si no, debajo, y al pasar el ratón por
  una fila se resalta su grupo. Sobre la foto queda solo el número de cada grupo: con los tamaños
  encima, los rótulos de grupos cercanos se pisaban. Sale de la zona oscura entera (umbra y penumbra) sobre la esfera, con el
  escorzo corregido, y del radio del disco (695 700 km), sin necesitar la escala de placa. Se
  recalcula al corregir el conteo a mano y se guarda con él. Por debajo de lo que emborrona el día
  (la anchura del limbo, unos 8000 km en las fotos de octubre) se da como «menos de».
- Nuevo: Número de Wolf de las fotos del Sol. En la galería, el interruptor «Anotaciones» sobre una
  foto del Sol (suelta o apilada de un vídeo) localiza el disco, aplana el oscurecimiento del limbo
  sobre el crudo lineal y cuenta las umbras (f) y los grupos (g, por separación angular sobre la
  esfera, sin necesitar saber dónde está el norte) → R = k·(10·g + f). El conteo se corrige
  tocando la foto (quitar o añadir manchas, unir o separar grupos), se guarda en el JSON de la
  foto y en la serie `datos/numero_wolf.csv`, que se ve en una gráfica con el filtro Sol. Con la
  orientación de la cámara conocida se dan las coordenadas heliográficas de cada grupo; P, B0 y
  L0 salen de las fórmulas de Meeus sin Internet. El factor k del observador va en `[Sol]
  factor_k` (`config.example.ini`). Módulo `manchas_solares.py`, capa
  `static/js/manchas_solares.js`, prueba `herramientas/probar_manchas_solares.py`. Umbrales
  afinados con 14 fotos reales del 27-sep, 10-oct y 17-oct-2026 (fotosfera local por cierre
  morfológico, umbral relativo al ruido, motas y limbo descartados): las nueve del 10-oct dan
  el mismo R. Las fotos sueltas guardan ahora el giro de Cámara en su JSON; las antiguas, sin
  él, se cuentan sobre el JPG.
- Nuevo: el disco del Sol medido sobre el crudo de cada foto (botón «Limbo y diámetro» del
  visor). El oscurecimiento del limbo en rojo, verde y azul (ley cuadrática ajustada al perfil
  radial, con el cielo restado); la temperatura de la fotosfera según la profundidad que se
  deduce de él (aproximación de Eddington-Barbier: en las fotos del 10-oct-2026 los tres colores
  dan 5380 K a profundidad óptica 0,3, el modelo gris de Eddington 5330 K); el radio, como el
  semieje mayor de la elipse ajustada al limbo, porque la refracción achata el vertical (medido
  0,40 % con el Sol a 15°, lo previsto); la distancia Tierra-Sol y el brillo del cielo junto al
  Sol (la calima, que marca la medida como poco fiable por encima del 8 %). En las 12 fotos
  reales con crudo el radio queda a ±0,15 % de la efeméride. Con el filtro Sol, la galería
  pinta el radio de cada foto sobre la curva del año (la órbita de la Tierra) y, con fotos de
  al menos cuatro meses, ajusta la excentricidad y la fecha del perihelio. Módulo
  `fotometria_solar.py` (medidas en `datos/medidas_sol.json`), gráficas
  `static/js/fotometria_solar.js`, prueba `herramientas/probar_fotometria_solar.py`.
- Arreglado: la descripción hablada del objeto al llegar con GoTo casi nunca sonaba en el campo. La
  pantalla mandaba el nombre con el tipo entre paréntesis («M 31 (Galaxia)»), el catálogo propio de
  172 descripciones sin Internet no lo reconocía y la app acababa en Wikipedia, que sin red no
  responde, y además leía en voz alta el aviso de «no se encontró información». Ahora el nombre va
  limpio, solo se sale a Wikipedia si hay red, sin descripción se calla, y la lectura automática se
  apaga en Configuración > Avisos por voz (`[Voz] describir_objeto`); el botón «Hablar info» sigue
  disponible a mano. También se evita que la llegada del GoTo se tratase dos veces (dos lecturas).
- Enfoque de día (Sol y Luna) en vivo más estable: medido con los vídeos reales de la Luna, el
  limbo de cada fotograma varía un 6-7 % por el seeing, así que el número es ahora el percentil 25
  de los últimos 2,5 s (los fotogramas con mejor seeing enseñan el desenfoque real) con histéresis,
  en vez de la mediana de 5 fotogramas que saltaba un 8 % entre lecturas. Debajo del recorte va la
  gráfica del último minuto con el mejor de la sesión, el recorte lleva su nombre («limbo» o
  «terminador»; el número es siempre el limbo) y el PC dice por voz «mejora», «empeora» o «igual»
  al girar el enfocador. Arreglado: con la Luna cortada por el borde de la imagen el círculo se
  ajustaba al terminador y el limbo salía falso y más fino, estropeando el «mejor» de la sesión;
  ahora se exigen 30 ángulos de limbo, el radio de la sesión y el disco quieto (con el pad o la
  mano en el tubo la exposición emborrona el limbo). Prueba `herramientas/probar_enfoque_dia.py`.
- El guiado por el disco del Sol o la Luna corrige moviendo los ejes a velocidad baja
  (`correccion_ejes.py`, MoveAxis en bucle cerrado con los codificadores) en vez de con un GoTo:
  con la Luna real del 21-oct, cada GoTo de 2′ hacía que la AZ GoTo se pasara unos 25′, parase y
  volviera (13 s de bandazo que sacaba el disco del encuadre del vivo). El sentido de cada eje se
  aprende solo y, si la montura no responde a MoveAxis, se vuelve al GoTo. Mientras se graba un
  vídeo la corrección espera (hasta 3 veces el umbral). Nueva clave `[FotoDia]
  guiado_velocidad_deg_s` (0 = GoTo como antes) y prueba `herramientas/probar_guiado_disco.py`.
- Humor: frases para los niveles bajos (5-25 %), que hasta ahora no tenían ninguna, en español y en
  inglés; «Probar» ya no menciona ningún fichero cuando no hay frase.
- Revelado de día nuevo (`revelado_dia.py`) para el apilado de los vídeos y las fotos del Sol y la
  Luna: el blanco va a lo más brillante de verdad con el balance ya aplicado (antes el 1,5 % más
  brillante del disco de la Luna salía blanco puro, sin detalle), curva con rodilla, realce del
  relieve por escalas solo dentro del disco, deconvolución por el limbo y saturación ajustable: con
  3–5 aparecen los colores de la Luna (mares azules, tierras altas ocres). La foto de día y el modo
  en vivo también ponen el blanco en el 99,99 % en vez del 99,9 %.
- Editor de día en la galería (`editor_dia.py`, «Editar» en las fotos con su crudo): cinco
  controles (exposición, contraste, detalle, nitidez, color) con vista previa automática en un
  segundo, firma, restaurar el original y, en las que vienen de un vídeo que sigue en el mini PC,
  volver a apilar con más o menos fotogramas y la rotación de campo elegida. El panel Vídeo de
  Cámara se queda solo con grabar y apilar: los ajustes se tocan en la galería.
- Arreglado el guiado por el disco del Sol o la Luna con la cámara girada en Cámara (giro de 180°):
  el desplazamiento del disco salía con el signo cambiado y cada corrección alejaba el disco del
  centro hasta sacarlo del campo. Afectaba también a «Sincronizar con el disco».
- «Sincronizar con el disco» borra antes el modelo de apuntado anterior de SynScan Pro
  (ClearSyncTo), para que la app no pregunte en su ventana qué hacer con la muestra nueva, y
  comprueba después que la montura se ha quedado con la posición enviada; si no, lo dice.
- Vídeo del Sol y la Luna y apilado de los mejores fotogramas («lucky imaging»): con el modo en
  vivo en marcha, «Grabar vídeo» guarda un SER en crudo (RAW16, binning 1, el recorte que se ve)
  en el disco del mini PC; el panel Vídeo de Cámara mide la nitidez de cada fotograma, se queda
  con los mejores (el 25 % de serie), los alinea al subpíxel, los apila, los afina y deja el
  resultado en la galería como una foto de día más (JPG firmado y FITS en color). Sección
  `[Video]` nueva en `config.example.ini` y prueba `herramientas/probar_apilado_video.py`.
- El afinado del apilado del vídeo es una deconvolución del disco (Richardson-Lucy) con el
  desenfoque medido en su propio limbo, 4 iteraciones por punto del deslizador; sin disco
  (paisaje) queda la máscara de desenfoque. El apilado lineal se guarda junto al SER y
  «Reafinar» lo revela otra vez con otro afinado en segundos, sin repetir el apilado. La
  «Nitidez» del editor de la galería no sirve para estas fotos: mide estrellas.
- El apilado del vídeo corrige la rotación de campo de la montura altacimutal: cada fotograma se
  gira alrededor del centro del disco según la hora de ese fotograma, la ubicación y la
  orientación de la cámara del último plate solving (hasta 1,5° en 2 minutos con el Sol a 75°
  de altura). La ubicación y la orientación se guardan con el vídeo al grabarlo.
- La rotación de campo del vídeo solo se corrige con montura altacimutal: al grabar se pregunta
  a la montura por ASCOM (AlignmentMode) y con una ecuatorial no se gira nada. La opción
  «Rotación de campo» del panel Vídeo (`[Video] rotacion_campo`: automatico, siempre, nunca)
  permite elegirlo a mano cuando la montura no lo dice bien, por ejemplo una altacimutal sobre
  cuña.
- Arreglado el alineado del apilado del vídeo, también sin giro: `cv2.phaseCorrelate` con
  ventana multiplicaba por ella la imagen de referencia en cada fotograma y la iba borrando, y
  el desplazamiento medido en el verde a media resolución fallaba hasta 0,8 px. Ahora se mide
  en el verde a resolución completa (0,1–0,2 px).
- Luna anotada: en las fotos de la Luna de la galería (las sueltas de Cámara y los apilados de
  vídeo), el interruptor «Anotaciones» pinta los mares, cráteres, montes, rimas y alunizajes con
  su nombre, los contornos de los mares, el limbo y el terminador. La libración y la iluminación salen de la fecha y el lugar de
  la foto (modelo de rotación de la UAI, comprobado con JPL Horizons) y el giro y el espejo de la
  propia foto, comparándola con un mapa de albedo; no hace falta Internet ni plate solving. Con la
  foto pequeña solo se nombra lo grande y ningún nombre pisa otro. Nombres del nomenclátor de la UAI,
  mapa y límites de los mares del LROC (dominio público) en `luna/`; prueba
  `herramientas/probar_luna_anotada.py`.
- Luna anotada también en Cámara: en el modo día, con la Luna elegida, el interruptor «Nombres de
  la Luna encima de la foto» pinta los mismos nombres y contornos sobre la foto que se ve. Con fotos
  sueltas, el continuo o el timelapse se anota cada foto nueva; en vivo, un fotograma cada 8 s (la
  Luna apenas se mueve y así no se carga el mini PC). El dibujo es común a la galería y a Cámara
  (`static/js/luna_anotada.js`).
- Luna anotada con un trozo de la Luna: con el disco cortado por el borde de la foto basta un arco
  del limbo iluminado de unos 40°; sin limbo a la vista (con una Barlow o un recorte del interior)
  se busca el trozo en la Luna que se debería ver, probando escala, giro y espejo. Si la foto encaja
  igual de bien en más de un sitio (poco limbo, o una zona lisa de un mar o de las tierras altas),
  no se anota y se dice por qué, en vez de poner los nombres en otro sitio. En vivo, el trozo se
  sigue desde el fotograma anterior (0,3 s en vez de la búsqueda completa, de 2 a 8 s). El mapa de
  albedo pasa a 2048×1024 (unos 5 km por píxel).
- Luna anotada: cuando no se puede anotar, el motivo y el tiempo quedan en el log (en Cámara, el
  mismo motivo una vez por minuto, para no llenarlo en vivo). Una foto sin Luna (negra, con la tapa
  puesta) se rechaza al momento, sin buscarla como trozo del interior.
- Asistente de puesta en estación para monturas ecuatoriales (botón en Alineación cuando la montura
  se declara ecuatorial): tres fotos resueltas con ASTAP girando solo el eje de AR miden el error del
  eje polar en altura y acimut, y después un bucle de fotos dice en grande, con flechas y por voz,
  cuánto girar cada tornillo hasta bajar de la tolerancia (2′ de serie). Si el tubo está en la
  posición de inicio apuntando al polo, la app lo aparta sola; con montura alemana gira hacia el lado
  que no cruce el meridiano; la referencia del ajuste descuenta la deriva propia de una montura mal
  puesta en estación. Sección `[PuestaEnEstacion]` nueva en `config.example.ini` y prueba
  `herramientas/probar_puesta_estacion.py` (montura falsa con error conocido, sin ASTAP).
- La cabecera dice junto al icono de la montura si está en modo altacimutal («AltAz») o ecuatorial
  («Eq»), también en el móvil; el chip del Inicio lo añade tras el sistema de coordenadas. Es lo que
  declara el driver por ASCOM (AlignmentMode) al conectar; si no lo dice, no aparece nada.
- Arreglado: el dithering del apilado ya no hace que el encuadre se vaya desplazando durante la
  noche. Antes cada movimiento salía de donde había quedado el anterior y se acumulaban (del orden
  de 100 px en 300 fotos con 15 px de amplitud). Ahora cada movimiento va a un punto al azar a
  hasta `amplitud_px` del punto de partida, y cada punto queda a al menos media amplitud del
  anterior. Si otra cosa mueve la montura (un GoTo, un centrado), ese sitio pasa a ser el punto de
  partida. Se mueve con MoveAxis a velocidad baja, como el guiado por el disco, en vez de con un
  GoTo, que en la AZ GoTo se pasa unos 25′ y vuelve. Clave nueva `[Dithering] velocidad_deg_s`
  (0 = con GoTo). Módulo `dither.py`, prueba `herramientas/probar_dither.py`.
- Arreglado: la corrección por ejes del guiado por el disco ya no vuelve al GoTo cuando, tras un
  primer paso bueno, otro paso no gana nada: es el límite de precisión (el cielo corre unos 15″/s
  mientras el eje se mueve sin seguimiento), no una montura que no responde.
- Arreglado: las anotaciones de la galería, del editor y del apilado en vivo ya no fallan en
  campos muy densos de la Vía Láctea (M 17 del 8-oct: «ASTAP no ha podido resolver la foto»). Con
  la tolerancia de serie (0,007) casi ningún cuadrilátero de estrellas cuadraba con el catálogo;
  si ASTAP no resuelve, ahora se repite con `-t 0.01` y la solución solo se acepta si la escala
  cuadra con FOCALLEN y XPIXSZ (±10 %) y el centro queda a menos de 5° de donde apuntaba la
  montura. El fallo queda además en el log. Prueba `herramientas/probar_tolerancia_astap.py`.
- Arreglado: las marcas de tiempo de los vídeos SER iban una hora antes en invierno (dos en
  verano): `grabador_video.py` pasaba la hora UTC como si fuera local. La rotación de campo del
  apilado se calculaba con el Sol de una hora antes; en los tres vídeos del Sol del 25-oct el giro
  en 2 min salía de 0,34° en vez de 0,25° (un 27 % de más, hasta 0,09° de error, medio píxel en el
  limbo). Ahora cada fotograma lleva la hora UTC exacta y la cabecera la local y la UTC, como pide
  el formato (lo leen bien AutoStakkert, PIPP y SER Player). Los vídeos ya grabados se corrigen al
  leerlos con la hora de inicio de su `.json`. Prueba en `herramientas/probar_apilado_video.py`.

## 1.2.2 · 2026-10-16

- Una sola versión para instalar: «Actualizar desde GitHub» (en Configuración y en
  `actualizar_desde_github.bat`) solo ofrece la última release. Desaparecen el botón «Actualizar a
  master» y la opción `/master`, que instalaban lo último en desarrollo sin publicar. Se mantiene
  «Volver a la anterior» para deshacer una actualización.

## 1.2.1 · 2026-10-16

- Librerías al día por seguridad: Flask 3.1.3, Werkzeug 3.1.9, Jinja2 3.1.6, Requests 2.33.0 y
  Pillow 12.3.0. Cierran los 31 avisos que GitHub encontró al publicar el proyecto; 12 son graves:
  11 de Pillow (al abrir imágenes, PDF o fuentes manipuladas) y 1 de Werkzeug. En el mini PC,
  `actualizar_desde_github.bat` reinstala las librerías solo.
- Nueva prueba `herramientas/probar_servidor.py` en la comprobación de cada cambio: arranca el
  servidor web sin equipo y pide las pantallas principales en español e inglés. Detecta versiones de
  librerías que no encajan entre sí, que antes pasaban la comprobación en verde.
- El actualizador acepta etiquetas de versión movidas en GitHub (`git fetch --force --tags`). Un mini
  PC que ya fuera clon antes del 16-oct-2026 necesita una vez `git fetch --force --tags origin`
  (ver INSTALACION.md).

## 1.2.0 · 2026-10-16

- Editor de la galería: el color (brillo, temperatura, SCNR, saturación), la firma y unas **curvas por
  puntos de control** nuevas (RGB y por canal, como las del Seestar) se aplican al instante en el
  propio navegador, sobre una base que el mini PC calcula una vez; así se puede retocar una foto
  mientras la app apila, hace un mosaico o un cometa, sin esperar a cada vista previa. Al guardar,
  el servidor aplica los mismos ajustes en coma flotante a resolución completa y las curvas quedan
  guardadas con la foto. El mismo panel de curvas está en «Procesado de la vista previa» del apilado
  (con el histograma de la vista previa de fondo): se aplican al apilado en vivo y al guardar en la
  galería, van en los presets y en `[Procesado] curvas` de config.ini.
- Mosaico terminado: el panel enseña la miniatura del mosaico con enlaces para verlo en el visor, en la
  galería y en el editor (también tras reiniciar la app), y el botón grande de guardar guarda el mosaico
  cuando es la vista elegida en vez de avisar de que no hay apilado.
- **ScopePower en inglés.** La app habla español o inglés (pantallas, voz del PC, humor, descripciones
  de objetos y constelaciones). Se elige en el primer paso del asistente de configuración, en la
  página de bienvenida o en Configuración > Idioma, y vale para todos los dispositivos conectados.
  Traducciones en `traducciones/` (gettext); reglas para añadir textos en CONTRIBUTING.md y
  `README_en.md` para quien llega desde fuera. *ScopePower now speaks English: choose it in the
  setup wizard or in Settings > Language.*
- La voz del PC elige sola una voz del idioma de la app y Configuración avisa si no hay ninguna instalada.
- Los resúmenes de Wikipedia vuelven a descargarse: la Wikipedia rechazaba la identificación por
  defecto de la librería `wikipedia`.
- Humor de la voz escondido de serie: se habilita con la casilla «Comentarios de a bordo» de Avisos por voz
  en Configuración (arranca al 50 %); hasta entonces el botón «Humor» no aparece y no se dice ninguna frase.
- Configuración: la espera de estabilización tras mover la montura pasa a «Equipo y captura» y vale para
  cualquier montura ASCOM; desaparece la tarjeta «Montura SynScan» (la Alineación Automática sigue
  borrando las sincronizaciones al empezar). El desplegable de la cámara se llama «Driver de la cámara»,
  sin «(ASCOM)», porque también lista las cámaras por SDK nativo.
- Fuera la subida por FTP de la vista previa del apilado (y la sección `[FTP]` de config.ini): la
  publicación de fotos volverá más adelante con una API.
- El recorrido guiado por constelaciones sale del menú de inicio (la página sigue en `/constelacion`).

## 1.1.0 · 2026-10-15

- Actualizar desde GitHub: `actualizar_desde_github.bat` en el mini PC (última release o `/master`, 
  `/volver` a la versión anterior) y botón «Actualizar desde GitHub» en Configuración, que comprueba la 
  última release, enseña lo que entra y reinicia la app. `copiar_a_campo.bat` sigue valiendo sin Internet.

## 1.0.0 · 2026-10-15

Primera versión pública. Resume lo que hay tras un año de uso en el campo:

- GoTo por nombre o por voz con catálogo local y centrado automático por plate solving (ASTAP).
- Apilado en tiempo real con rechazo de fotos malas, darks y flats de biblioteca, detección de
  rastros de aviones y satélites, estirado multiescala y reducción de ruido por escalas.
- Galería con editor: revelado, encuadre, deconvolución, calibración de color con las estrellas,
  anotaciones NGC/IC y composición de cometas.
- Planetario sin Internet (Celestia Atlas), «Esta noche» y plan de la noche automático.
- Modos mosaico, cometa, seguimiento de objetos en movimiento, foto y guiado de día (Sol y Luna),
  timelapse.
- Cámaras por ASCOM o por SDK nativo (Player One, ZWO, QHY, familia ToupTek, webcams).
- Montura SynScan por ASCOM o por UDP directo, pad de velocidades, alineación, aparcado y
  vigilante del seguimiento sidéreo.
- Avisos por voz con nivel de humor, anuncio de la IP, aviso de espacio en disco, punto de acceso
  wifi, asistente de configuración inicial e instalador para un PC sin Python.
- Eliminado el sistema de activación de las versiones anteriores: la app es libre (GPL-3.0).
