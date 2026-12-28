# autoenfoque.py
#
# Enfoque automático con el enfocador motorizado (enfocador.py), mientras el modo en vivo
# (vivo_dia.py) está en marcha con el interruptor «Enfoque: solo verde». No hace fotos propias:
# el vivo ya mide cada fotograma con enfoque.py y se lo pasa aquí con anotar(). Así vale lo mismo
# de noche con una estrella que de día con el Sol o la Luna, y se ve en el móvil mientras se mueve.
#
# Qué se mide en cada fotograma (lo mismo que ya enseña Cámara en vivo):
#   - Estrellas sin máscara: la mediana del FWHM en verde de las estrellas del campo que se pueden
#     medir (hasta 25, sin saturar, redondas y separadas: enfoque.estrellas_del_campo); con menos de
#     3, el de la más brillante. Los fotogramas movidos (al mover el enfocador el tubo vibra) y los
#     que no tienen estrella no cuentan.
#   - Estrella con la máscara de Bahtinov: el desvío del pico central de ese fotograma, con signo.
#   - Sol o Luna: la anchura del limbo de ese fotograma.
#
# Dos métodos:
#
#   Curva en V (estrella sin máscara, Sol y Luna). Se mide en `puntos_curva` posiciones separadas
#   `paso_curva` pasos, la mitad a cada lado de donde está el enfocador. Si el mínimo queda en un
#   extremo, se alarga la curva por ese lado (hasta dos veces). Luego se ajusta una hipérbola,
#   valor = √(a² + k²·(x − c)²): es lo que se midió con el Sol el 25-oct-2026 (el limbo es
#   √(suelo² + desenfoque²), con el suelo del seeing y la óptica) y lo mismo vale para el FWHM de
#   una estrella. Elevada al cuadrado es una parábola en x, así que se ajusta por mínimos cuadrados
#   sin iterar, y el foco es su vértice c. Si no sale una V (la curva es plana o no abre hacia
#   arriba), va al mejor punto medido y lo dice.
#   En cada punto se mide `segundos_punto` y al menos `fotogramas_punto` fotogramas buenos: con el
#   Sol y la Luna el valor es el percentil 25 (los fotogramas con mejor seeing son los que enseñan
#   el desenfoque real, como HistorialLimbo); con estrellas, la mediana.
#
#   Bahtinov (con la máscara puesta). El desvío del pico central cambia en línea recta con el
#   enfoque y vale cero en el foco: se mide aquí y un `paso_curva` más allá, se calcula dónde
#   la recta corta el cero, se va allí y se repite con todos los puntos hasta que el desvío baja
#   de UMBRAL_BAHTINOV_AUTO. Suele bastar con tres o cuatro posiciones.
#
# La holgura: a cada posición se llega siempre subiendo. Si hay que bajar, se baja de más
# (`holgura` + un paso) y se sube hasta ella, así el piñón ya ha recorrido todo el juego.
#
# Al acabar se guarda la posición, la temperatura y el valor en datos/enfocador.json, uno por
# tipo («noche», «sol», «luna»): el filtro solar cambia el foco, y el botón «Ir al último foco»
# arranca la siguiente vez cerca y solo hay que afinar.
import json
import logging
import os
import threading
import time

import numpy as np

from idioma import _, N_

log = logging.getLogger("scopepower.autoenfoque")

RUTA_GUARDADOS = "datos/enfocador.json"
UMBRAL_BAHTINOV_AUTO = 0.15     # px del sensor: desvío al que se da la Bahtinov por centrada (la ayuda a mano usa 0,3)
ITERACIONES_BAHTINOV = 8
AMPLIACIONES_CURVA = 2          # veces que se alarga la curva si el mínimo cae en un extremo
CONTRASTE_MINIMO = 1.15         # el peor punto de la curva tiene que ser un 15 % peor que el mejor
SALTO_MAXIMO_BAHTINOV = 6       # pasos de la curva que se deja saltar a la recta de una vez
ESTRELLAS_MINIMAS = 3           # con menos estrellas medibles en el campo, la más brillante sola
ESPERA_FOTOGRAMAS_S = 20.0      # sin fotogramas en tanto tiempo (más la exposición) se da por perdido el vivo

METODOS = {"auto": N_("automático"), "curva": N_("curva en V"), "bahtinov": N_("Bahtinov"), "calibrar": N_("calibración")}

# Calibración (ver _calibrar)
RAZON_CALIBRACION = 2.5         # se aleja del foco hasta que la medida es 2,5 veces la mejor
SUBIDA_CURVA = 3.0              # paso_curva tal que en los extremos de la curva la medida sea 3 veces la del foco
SOBREPASO_CALIBRACION = 500     # holgura supuesta mientras no se sabe la de verdad
DOBLES_CALIBRACION = 12         # como mucho, 12 duplicaciones del salto (de 5 pasos a 10 000)


class Cancelado(Exception):
    pass


# ─── Cálculo ─────────────────────────────────────────────────────────────────

def ajustar_hiperbola(xs, ys):
    """
    Ajusta valor = √(a² + k²·(x − c)²) a los puntos. Devuelve None si hay menos de 4 o si
    no sale una V; si no, {"centro", "minimo", "r2", "curva": [[x, y], ...]} (la curva, para pintarla).
    """
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    bien = np.isfinite(x) & np.isfinite(y) & (y > 0)
    x, y = x[bien], y[bien]
    if len(x) < 4 or np.ptp(x) == 0:
        return None
    xm, s = float(np.mean(x)), float(np.ptp(x)) / 2.0
    u = (x - xm) / s                    # para que el sistema no salga mal condicionado con pasos de miles

    def resolver(u, y):
        # y² = c0 + c1·u + c2·u², con peso 1/y: el error de cada medida es de unas décimas de píxel,
        # sea cual sea el valor, y en y² crece con y
        A = np.stack([np.ones_like(u), u, u * u], axis=1) / y[:, None]
        coef, *__ = np.linalg.lstsq(A, (y * y) / y, rcond=None)
        return coef

    coef = resolver(u, y)
    # Un punto que se aparta mucho (una nube, una ráfaga de viento) se quita y se vuelve a ajustar
    if len(u) >= 6:
        pred = np.sqrt(np.clip(coef[0] + coef[1] * u + coef[2] * u * u, 1e-9, None))
        res = np.abs(y - pred)
        mad = 1.4826 * float(np.median(np.abs(res - np.median(res)))) + 1e-6
        peor = int(np.argmax(res))
        if res[peor] > 4.0 * mad + 0.05 * float(np.median(y)):
            quedan = np.arange(len(u)) != peor
            u, y = u[quedan], y[quedan]
            coef = resolver(u, y)
    c0, c1, c2 = (float(v) for v in coef)
    if c2 <= 0:
        return None
    centro_u = -c1 / (2.0 * c2)
    a2 = c0 - c1 * c1 / (4.0 * c2)
    if a2 <= 0:
        a2 = 1e-6                       # la V perfecta: el vértice toca el cero
    pred = np.sqrt(np.clip(c0 + c1 * u + c2 * u * u, 1e-9, None))
    ss = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - float(np.sum((y - pred) ** 2)) / ss if ss > 0 else 0.0
    xs_curva = np.linspace(float(x.min()), float(x.max()), 41)
    uc = (xs_curva - xm) / s
    ys_curva = np.sqrt(np.clip(c0 + c1 * uc + c2 * uc * uc, 1e-9, None))
    # k: lo que crece la medida por paso lejos del foco (la pendiente de la V)
    return {"centro": xm + centro_u * s, "minimo": float(np.sqrt(a2)), "k": float(np.sqrt(c2)) / s, "r2": round(r2, 3),
            "curva": [[round(float(a), 1), round(float(b), 3)] for a, b in zip(xs_curva, ys_curva)]}


def cero_de_recta(xs, ys):
    """Dónde corta el cero la recta de los puntos (x, desvío). Devuelve (cero, pendiente) o None."""
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    if len(x) < 2 or np.ptp(x) == 0:
        return None
    m, b = np.polyfit(x, y, 1)
    if m == 0:
        return None
    return float(-b / m), float(m)


def muestra(info):
    """(tipo, valor) de lo que midió enfoque.py en un fotograma del vivo, o None si no vale."""
    if not info:
        return None
    if "limbo" in info:
        v = info["limbo_foto"] if "limbo_foto" in info else info.get("limbo")
        return ("disco", float(v)) if v is not None and np.isfinite(v) and v > 0 else None
    b = info.get("bahtinov")
    if b and b.get("desvio_foto") is not None:
        return ("bahtinov", float(b["desvio_foto"]))
    if info.get("movida") or info.get("sin_estrella"):
        return None                     # el tubo se movió o pasa una nube: no vale ninguna estrella de ese fotograma
    # Con varias estrellas, la mediana de su FWHM (el seeing la mueve menos que la de una sola)
    if info.get("n_estrellas", 0) >= ESTRELLAS_MINIMAS and info.get("fwhm_campo"):
        return ("estrella", float(info["fwhm_campo"]))
    if info.get("saturada"):
        return None
    v = info.get("fwhm_g")
    return ("estrella", float(v)) if v is not None and np.isfinite(v) and v > 0 else None


def resumir(tipo, valores):
    """Un valor por punto: percentil 25 con el Sol y la Luna (el seeing), mediana con estrellas y Bahtinov."""
    v = np.asarray(valores, dtype=float)
    if tipo == "disco":
        return float(np.percentile(v, 25))
    return float(np.median(v))


def tipo_guardado(objetivo):
    o = str(objetivo or "").lower()
    return o if o in ("sol", "luna") else "noche"


def leer_guardados(ruta=RUTA_GUARDADOS):
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        return {k: v for k, v in datos.items() if isinstance(v, dict) and "posicion" in v}
    except (OSError, ValueError):
        return {}


def guardar(tipo, datos, ruta=RUTA_GUARDADOS):
    todos = leer_guardados(ruta)
    todos[tipo] = datos
    try:
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(todos, f, indent=1)
        os.replace(tmp, ruta)
    except OSError as e:
        log.warning("No se pudo guardar el foco en %s: %s", ruta, e)


# ─── El trabajo ──────────────────────────────────────────────────────────────

class TrabajoAutoenfoque:
    def __init__(self, reloj=time.monotonic, ruta_guardados=RUTA_GUARDADOS):
        self.reloj = reloj
        self.ruta_guardados = ruta_guardados
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._cancelar = threading.Event()
        self._hilo = None
        self.en_curso = False
        self._reiniciar()

    def _reiniciar(self):
        self.fase = ""
        self.mensaje = ""
        self.error = ""
        self.metodo = ""
        self.tipo = ""
        self.objetivo = ""
        self.puntos = []                # [{"p": posición, "v": valor, "n": fotogramas}]
        self.ajuste = None
        self.destino = None
        self.resultado = None
        self._muestras = []             # (t, tipo, valor) del punto que se está midiendo
        self._t_listo = float("inf")
        self._t_ultimo = None           # último fotograma recibido (para saber si el vivo sigue)
        self._exposicion = 0.0
        self._subiendo = False

    # ── Desde el vivo ────────────────────────────────────────────────────
    def anotar(self, info, exposicion_s=0.0):
        """Un fotograma medido por enfoque.py. Lo llama el bucle del vivo con cada uno."""
        if not self.en_curso:
            return
        t = self.reloj()
        m = muestra(info)
        with self._cond:
            self._t_ultimo = t
            self._exposicion = float(exposicion_s or 0.0)
            # El fotograma tiene que haber empezado a exponerse con el enfocador ya quieto y asentado
            if m is not None and t >= self._t_listo + self._exposicion:
                self._muestras.append((t, m[0], m[1]))
            self._cond.notify_all()

    # ── Desde la web ─────────────────────────────────────────────────────
    def estado(self):
        with self._lock:
            return {"en_curso": self.en_curso, "fase": self.fase, "mensaje": self.mensaje, "error": self.error,
                    "metodo": self.metodo, "tipo": self.tipo, "objetivo": self.objetivo,
                    "puntos": list(self.puntos), "ajuste": self.ajuste, "destino": self.destino,
                    "resultado": self.resultado}

    def iniciar(self, enfocador, conf, metodo="auto", objetivo="", voz=None, vivo_activo=None, guardar_config=None,
                volver_si_falla=False):
        """
        Arranca en un hilo. `enfocador`: enfocador.Enfocador; `conf`: enfocador.leer_config();
        `vivo_activo`: función que dice si el vivo sigue en marcha; `guardar_config`: función
        ({clave: valor}) que escribe en [Enfocador] lo que mide la calibración. `volver_si_falla`: si
        falla o se para, el enfocador vuelve a donde estaba (el reenfoque en mitad del apilado).
        """
        if metodo not in METODOS:
            raise ValueError(_("Método de enfoque desconocido"))
        with self._lock:
            if self.en_curso:
                raise RuntimeError(_("El autoenfoque ya está en marcha"))
            self._reiniciar()
            self.en_curso = True
            self.metodo, self.objetivo = metodo, str(objetivo or "")
        self._cancelar.clear()
        self._hilo = threading.Thread(target=self._ejecutar, name="autoenfoque", daemon=True,
                                      args=(enfocador, conf, metodo, voz, vivo_activo or (lambda: True), guardar_config, volver_si_falla))
        self._hilo.start()

    def parar(self):
        self._cancelar.set()
        with self._cond:
            self._cond.notify_all()

    def esperar(self, timeout=None):
        if self._hilo:
            self._hilo.join(timeout)
        return not self.en_curso

    # ── Por dentro ───────────────────────────────────────────────────────
    def _msg(self, texto, fase=None):
        with self._lock:
            self.mensaje = texto
            if fase is not None:
                self.fase = fase
        log.info("Autoenfoque: %s", texto)

    def _volver_a(self, enfocador, posicion, conf):
        """A `posicion` llegando desde abajo, aunque se haya pedido parar. Nunca lanza."""
        try:
            enfocador.mover(max(0, posicion - int(conf["holgura"]) - int(conf["paso_curva"])))
            enfocador.mover(posicion)
            log.info("Autoenfoque sin terminar: el enfocador vuelve a %d", posicion)
        except Exception as e:
            log.warning("Autoenfoque sin terminar: el enfocador no pudo volver a %d (%s)", posicion, e)

    def _ejecutar(self, enfocador, conf, metodo, voz, vivo_activo, guardar_config=None, volver_si_falla=False):
        pos0 = None
        decir = (lambda t: voz.decir(t, categoria="capturas")) if voz else (lambda t: None)
        try:
            self._msg(_("empezando"), fase="empezando")
            if metodo == "calibrar":
                # Mientras no se sabe la holgura, se supone grande: así cada punto se mide de verdad subiendo
                conf = dict(conf, holgura=max(int(conf["holgura"]), SOBREPASO_CALIBRACION))
            pos0 = int(enfocador.estado()["posicion"])
            self._ir(enfocador, pos0, conf)
            tipo, valor = self._medir(conf, vivo_activo, pos0)
            if metodo == "auto":
                metodo = "bahtinov" if tipo == "bahtinov" else "curva"
            if metodo == "bahtinov" and tipo != "bahtinov":
                raise RuntimeError(_("no se ve la cruz de la Bahtinov: pon la máscara o usa la curva en V"))
            if metodo == "calibrar" and tipo == "bahtinov":
                raise RuntimeError(_("para calibrar, quita la máscara de Bahtinov: se mide con la estrella o el disco"))
            if metodo == "curva" and tipo == "bahtinov":
                raise RuntimeError(_("con la máscara de Bahtinov puesta la curva en V no sirve: quítala o usa el método Bahtinov"))
            with self._lock:
                self.metodo, self.tipo = metodo, tipo
            decir(_("Autoenfoque: {metodo}", metodo=_(METODOS[metodo])))
            calibracion = None
            if metodo == "bahtinov":
                final = self._bahtinov(enfocador, conf, vivo_activo, pos0, valor)
            elif metodo == "calibrar":
                final, calibracion = self._calibrar(enfocador, conf, vivo_activo, pos0, valor)
                if guardar_config:
                    guardar_config({"paso_curva": calibracion["paso_curva"], "holgura": calibracion["holgura"],
                                    "calibrado": time.strftime("%Y-%m-%d %H:%M")})
            else:
                final = self._curva(enfocador, conf, vivo_activo, pos0, tipo)
            est = enfocador.estado()
            resultado = {"posicion": int(est["posicion"]), "valor": round(final, 2), "tipo": tipo, "metodo": metodo,
                         "temperatura": est.get("temperatura"), "fecha": time.strftime("%Y-%m-%d %H:%M")}
            guardar(tipo_guardado(self.objetivo), resultado, self.ruta_guardados)
            if calibracion:
                resultado["calibracion"] = calibracion
            with self._lock:
                self.resultado = resultado
            if calibracion:
                texto = _("calibrado: {paso} pasos entre puntos de la curva y holgura de {h} pasos; foco en {p}",
                          paso=calibracion["paso_curva"], h=calibracion["holgura"], p=resultado["posicion"])
            elif tipo == "bahtinov":
                texto = _("foco en {p}: Bahtinov a {v} px", p=resultado["posicion"], v=round(abs(final), 2))
            elif tipo == "disco":
                texto = _("foco en {p}: limbo de {v} px", p=resultado["posicion"], v=round(final, 2))
            else:
                texto = _("foco en {p}: estrella de {v} px", p=resultado["posicion"], v=round(final, 2))
            self._msg(texto, fase="terminado")
            decir(_("Autoenfoque terminado"))
        except Cancelado:
            enfocador.parar()
            if volver_si_falla and pos0 is not None:
                self._volver_a(enfocador, pos0, conf)
            self._msg(_("parado"), fase="parado")
        except Exception as e:
            if isinstance(e, RuntimeError):
                log.warning("Autoenfoque: %s", e)     # lo esperable (curva plana, sin estrella...): sin traza
            else:
                log.exception("Autoenfoque: falló")
            if volver_si_falla and pos0 is not None:
                self._volver_a(enfocador, pos0, conf)
            with self._lock:
                self.error = str(e)
                self.fase = "error"
            decir(_("El autoenfoque ha fallado"))
        finally:
            with self._lock:
                self.en_curso = False

    def _comprobar_cancelado(self):
        if self._cancelar.is_set():
            raise Cancelado()

    def _ir(self, enfocador, posicion, conf):
        """Lleva el enfocador a `posicion` llegando siempre desde abajo (ver la holgura arriba)."""
        self._comprobar_cancelado()
        actual = int(enfocador.estado()["posicion"])
        sobrepaso = int(conf["holgura"]) + int(conf["paso_curva"])
        if posicion < actual or (not self._subiendo and posicion - actual < sobrepaso):
            enfocador.mover(max(0, posicion - sobrepaso), cancelar=self._cancelar)
            self._comprobar_cancelado()
        final = enfocador.mover(posicion, cancelar=self._cancelar)
        self._subiendo = True
        self._comprobar_cancelado()
        with self._lock:
            self.destino = int(final)
        return int(final)

    def _medir(self, conf, vivo_activo, posicion):
        """Mide en la posición actual. Devuelve (tipo, valor)."""
        self._msg(_("midiendo en {p}", p=posicion), fase="midiendo")
        with self._cond:
            self._muestras = []
            self._t_listo = self.reloj() + float(conf["asentamiento_s"])
            t_inicio = self.reloj()
            while True:
                self._comprobar_cancelado()
                ahora = self.reloj()
                buenas = len(self._muestras)
                if buenas >= conf["fotogramas_punto"] and ahora - self._t_listo >= self._exposicion + conf["segundos_punto"]:
                    break
                limite = float(conf["asentamiento_s"]) + float(conf["segundos_punto"]) + ESPERA_FOTOGRAMAS_S + 10.0 * self._exposicion
                if ahora - t_inicio > limite:
                    if not vivo_activo():
                        raise RuntimeError(_("el modo en vivo se ha parado"))
                    if buenas == 0:
                        raise RuntimeError(_("en {p} no se pudo medir el enfoque: ¿se ve la estrella o el disco?", p=posicion))
                    break
                self._cond.wait(0.2)
            muestras = list(self._muestras)
            self._t_listo = float("inf")
        tipos = [m[1] for m in muestras]
        tipo = max(set(tipos), key=tipos.count)
        valor = resumir(tipo, [m[2] for m in muestras if m[1] == tipo])
        with self._lock:
            self.puntos.append({"p": int(posicion), "v": round(valor, 3), "n": tipos.count(tipo)})
        log.info("Autoenfoque: %s en %d = %.3f (%d fotogramas)", tipo, posicion, valor, tipos.count(tipo))
        return tipo, valor

    def _puntos_de(self):
        with self._lock:
            pts = list(self.puntos)
        # Una posición medida dos veces: la última (el tubo ya asentado del todo)
        por_pos = {}
        for pt in pts:
            por_pos[pt["p"]] = pt["v"]
        xs = sorted(por_pos)
        return xs, [por_pos[x] for x in xs]

    def _curva(self, enfocador, conf, vivo_activo, pos0, tipo):
        paso, n = int(conf["paso_curva"]), int(conf["puntos_curva"])
        maximo = int(enfocador.estado()["maximo"] or 0)
        mitad = n // 2
        inicio = max(0, pos0 - mitad * paso)
        posiciones = [inicio + i * paso for i in range(n)]
        if maximo:
            posiciones = [p for p in posiciones if p <= maximo]
        with self._lock:
            self.puntos = []        # el punto de partida se vuelve a medir dentro de la curva
        self._recorrer(enfocador, conf, vivo_activo, posiciones)
        for __ in range(AMPLIACIONES_CURVA):
            xs, ys = self._puntos_de()
            k = int(np.argmin(ys))
            if k == 0 and xs[0] > 0:
                nuevas = [p for p in (xs[0] - i * paso for i in range(mitad, 0, -1)) if p >= 0]
            elif k == len(xs) - 1 and (not maximo or xs[-1] < maximo):
                nuevas = [xs[-1] + i * paso for i in range(1, mitad + 1)]
                if maximo:
                    nuevas = [p for p in nuevas if p <= maximo]
            else:
                break
            if not nuevas:
                break
            self._msg(_("el mínimo está en un extremo: alargo la curva"))
            self._recorrer(enfocador, conf, vivo_activo, nuevas)
        xs, ys = self._puntos_de()
        k = int(np.argmin(ys))
        ajuste = ajustar_hiperbola(xs, ys)
        plana = max(ys) < CONTRASTE_MINIMO * min(ys)
        if plana:
            # Todos los puntos casi iguales: o la estrella no se ve bien o los pasos son cortos
            self._ir(enfocador, pos0, conf)
            raise RuntimeError(_("la curva sale plana: sube «paso_curva» en [Enfocador] (ahora {paso} pasos). "
                                 "El enfocador vuelve a donde estaba", paso=paso))
        if ajuste and xs[0] - paso / 2.0 <= ajuste["centro"] <= xs[-1] + paso / 2.0 and 0 < k < len(xs) - 1:
            objetivo = int(round(ajuste["centro"]))
        else:
            objetivo = xs[k]
            self._msg(_("la curva no tiene forma de V: voy al mejor punto medido"))
        with self._lock:
            self.ajuste = ajuste
        self._msg(_("vuelvo al foco: {p}", p=objetivo), fase="moviendo")
        self._ir(enfocador, objetivo, conf)
        __, valor = self._medir(conf, vivo_activo, objetivo)
        return valor

    def _recorrer(self, enfocador, conf, vivo_activo, posiciones):
        for p in sorted(posiciones):
            self._msg(_("moviendo a {p}", p=p), fase="moviendo")
            self._ir(enfocador, p, conf)
            self._medir(conf, vivo_activo, p)

    def _bahtinov(self, enfocador, conf, vivo_activo, pos0, desvio0):
        paso = int(conf["paso_curva"])
        maximo = int(enfocador.estado()["maximo"] or 0)
        if abs(desvio0) <= UMBRAL_BAHTINOV_AUTO:
            return desvio0
        pos, ultimo = pos0 + paso, desvio0
        for __ in range(ITERACIONES_BAHTINOV):
            pos = max(0, min(pos, maximo)) if maximo else max(0, pos)
            self._msg(_("moviendo a {p}", p=pos), fase="moviendo")
            self._ir(enfocador, pos, conf)
            tipo, ultimo = self._medir(conf, vivo_activo, pos)
            if tipo != "bahtinov":
                raise RuntimeError(_("se ha perdido la cruz de la Bahtinov en {p}: ¿muy desenfocado o una nube?", p=pos))
            if abs(ultimo) <= UMBRAL_BAHTINOV_AUTO:
                return ultimo
            xs, ys = self._puntos_de()
            # Lejos del foco la recta se tuerce un poco: con muchos puntos, los tres más cerca del cero
            if len(xs) > 3:
                orden = np.argsort(np.abs(ys))[:3]
                xs, ys = [xs[i] for i in orden], [ys[i] for i in orden]
            r = cero_de_recta(xs, ys)
            if r is None or abs(r[1]) * paso < 0.05:
                raise RuntimeError(_("la Bahtinov casi no cambia al mover el enfocador: sube «paso_curva» en [Enfocador]"))
            cero = r[0]
            cerca = min(xs, key=lambda x: abs(x - cero))
            salto = SALTO_MAXIMO_BAHTINOV * paso
            pos = int(round(max(cerca - salto, min(cerca + salto, cero))))
            with self._lock:
                self.ajuste = {"centro": cero, "pendiente": r[1]}
        # No ha llegado: al mejor punto medido
        xs, ys = self._puntos_de()
        k = int(np.argmin(np.abs(ys)))
        self._msg(_("la Bahtinov no termina de centrarse: voy al mejor punto medido"))
        self._ir(enfocador, xs[k], conf)
        __, valor = self._medir(conf, vivo_activo, xs[k])
        return valor

    def _calibrar(self, enfocador, conf, vivo_activo, pos0, valor0):
        """
        Mide el paso de la curva y la holgura. Hace falta empezar más o menos enfocado (a ojo o con la
        Bahtinov) y sin la máscara.

        1. A cada lado de donde está, se aleja con saltos que se doblan (5, 10, 20... pasos) hasta que
           la medida es RAZON_CALIBRACION veces la mejor vista. Con esos puntos se ajusta la hipérbola:
           su mínimo a y su pendiente k dicen cuánto mide la V. paso_curva = el paso con el que, a
           mitad de la curva hacia cada lado, la medida es SUBIDA_CURVA veces la del foco:
           mitad·paso·k/a = √(SUBIDA² − 1).
        2. Holgura: en la ladera (a 3·a/k del foco, donde la medida cambia deprisa) se llega subiendo,
           se mide, se baja δ = 1,5·a/k pasos y se vuelve a medir. La hipérbola dice cuánto se ha movido
           de verdad el tubo; lo que falta hasta δ es lo que el piñón giró en vacío. Dos veces, y la media.
           Si sale casi δ, la holgura es mayor: se repite con δ tres veces mayor.
        Devuelve (valor en el foco, {"paso_curva", "holgura", "a", "k", "centro"}).
        """
        maximo = int(enfocador.estado()["maximo"] or 0)

        def dentro(p):
            p = max(0, int(round(p)))
            return min(p, maximo) if maximo else p

        mejor = valor0
        for signo in (1, -1):
            self._msg(_("calibrando: me alejo del foco hacia {lado}", lado=_("fuera") if signo > 0 else _("dentro")), fase="midiendo")
            d = 5
            for __ in range(DOBLES_CALIBRACION):
                p = dentro(pos0 + signo * d)
                if p == pos0:
                    break
                self._ir(enfocador, p, conf)
                __, v = self._medir(conf, vivo_activo, p)
                mejor = min(mejor, v)
                if v >= RAZON_CALIBRACION * mejor or p in (0, maximo):
                    break
                d *= 2
        xs, ys = self._puntos_de()
        ajuste = ajustar_hiperbola(xs, ys)
        if not ajuste or ajuste["k"] <= 0 or max(ys) < 1.5 * min(ys):
            raise RuntimeError(_("la calibración no encuentra la V: enfoca a ojo antes y comprueba que se ve la estrella o el disco"))
        with self._lock:
            self.ajuste = ajuste
        a, k, c = ajuste["minimo"], ajuste["k"], ajuste["centro"]
        largo = a / k                       # pasos en que la medida pasa de a a a·√2
        mitad = int(conf["puntos_curva"]) // 2
        paso = max(1, int(round(largo * np.sqrt(SUBIDA_CURVA ** 2 - 1.0) / mitad)))
        log.info("Calibración: a=%.3f k=%.5f/paso centro=%.0f → paso_curva %d", a, k, c, paso)

        def optica(v):
            """Dónde está el tubo (en pasos) en la ladera de arriba para que la medida valga v."""
            return c + largo * float(np.sqrt(max(0.0, (v / a) ** 2 - 1.0)))

        delta = int(round(1.5 * largo))
        holgura = None
        for __ in range(2):                 # si la holgura sale casi δ, otra vez con δ mayor
            arriba = dentro(c + 3.0 * largo + delta)
            estimas = []
            for __ in range(2):
                self._msg(_("calibrando: holgura con {d} pasos", d=delta), fase="midiendo")
                self._ir(enfocador, arriba, conf)
                __, v_arriba = self._medir(conf, vivo_activo, arriba)
                abajo = dentro(arriba - delta)
                self._comprobar_cancelado()
                enfocador.mover(abajo, cancelar=self._cancelar)      # bajando: el piñón recorre el juego
                self._subiendo = False
                __, v_abajo = self._medir(conf, vivo_activo, abajo)
                estimas.append((arriba - abajo) - (optica(v_arriba) - optica(v_abajo)))
            holgura = max(0.0, float(np.mean(estimas)))
            log.info("Calibración: holgura con δ=%d: %s → %.0f", delta, [round(e) for e in estimas], holgura)
            if holgura < 0.8 * delta:
                break
            delta *= 3
        holgura = int(5 * round(holgura / 5.0))
        calibracion = {"paso_curva": paso, "holgura": holgura, "a": round(a, 3), "k": round(k, 6), "centro": int(round(c))}
        # Al foco, ya con la holgura medida
        conf = dict(conf, holgura=holgura, paso_curva=paso)
        self._msg(_("vuelvo al foco: {p}", p=int(round(c))), fase="moviendo")
        self._ir(enfocador, dentro(c), conf)
        __, valor = self._medir(conf, vivo_activo, dentro(c))
        return valor, calibracion


trabajo = TrabajoAutoenfoque()
