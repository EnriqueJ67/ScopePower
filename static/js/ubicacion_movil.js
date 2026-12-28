// static/js/ubicacion_movil.js — posición GPS del móvil para la ubicación del observatorio.
// La usan Configuración (Ubicación y hora), el asistente de configuración inicial y, en segundo plano,
// todas las pantallas (base.html).
//
//   pedirUbicacionMovil({ alEstado(tipo, texto), alPosicion(coords) })
//     tipo "girando": esperando (texto puede llevar <b>); "error": no se pudo (texto plano)
//     coords: las de navigator.geolocation (latitude, longitude, altitude, accuracy)
//
// Chrome solo da el GPS en https (o en una dirección http declarada segura en chrome://flags). El límite
// de getCurrentPosition NO cuenta mientras Chrome espera a que se permita la ubicación: si no enseña la
// pregunta, la petición se queda colgada para siempre (pasó el 27-sep-2026). Por eso hay un vigilante
// propio y cada paso se anota en el log del PC (/observatorio/diagnostico).
//
// En el campo la tablet está en la wifi del mini PC, sin Internet: Android no puede situarse por las
// redes wifi (en casa tarda 4 s con ±50–90 m) y el GPS arranca en frío, sin ayuda de la red, lo que
// lleva minutos. Con 25 s de límite fallaba siempre fuera de casa (log del 1-nov al 7-dic). Ahora:
//   - al abrir cualquier pantalla, si el permiso ya está concedido, se escucha el GPS en segundo plano
//     sin preguntar nada ni bloquear la app; la posición queda en localStorage para las demás pantallas;
//   - si está a más de 1 km de la ubicación guardada se manda sola al PC (/sincronizar-movil), igual que la
//     hora si el reloj del PC se va más de un minuto. El PC dice en /estado-conexion si ahora puede ser
//     (sincronizar_movil): si no, o con la sincronización automática apagada en Configuración, sale el chip
//     en la cabecera, que la cambia de un toque, y Alineación lo recuerda. En cuanto se puede, va sola;
//   - solo lo hacen solos los móviles y las tabletas: un PC no tiene GPS y Chrome la adivina por la red,
//     así que con los dos abiertos cambiaría la buena. En un PC sigue estando el botón de Configuración;
//   - con dos móviles que no coinciden, el PC se queda con la más precisa (o la primera) y no van y vienen;
//   - una posición aproximada (hasta ±2 km) ya sirve mientras el GPS afina, si la distancia es mucho mayor;
//   - si en 10 min no la encuentra descansa 5 y vuelve a buscar, sin que haya que cambiar de pantalla;
//   - el botón espera hasta 3 min, y si el segundo plano ya tiene posición la usa al instante.
(function () {
    let vigilanteUbicacion = null;
    const ESPERA_AVISO_S = 10, ESPERA_GPS_S = 180, ESPERA_MAXIMA_S = 200;
    // Instalada como app (manifest display: fullscreen) no hay barra de direcciones ni su icono ⓘ: el permiso
    // se cambia abriendo la misma dirección en una pestaña de Chrome (los permisos son de la dirección)
    const EN_APP = window.matchMedia("(display-mode: fullscreen), (display-mode: standalone)").matches;
    // Android, iPhone o iPad (que se presenta como un Mac, y Android como Linux con «Sitio de escritorio»)
    const ES_MOVIL = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent)
        || (navigator.maxTouchPoints > 1 && !/Windows|CrOS/i.test(navigator.userAgent));
    // Identifica este navegador ante el PC, para distinguir a dos móviles abiertos a la vez
    const EQUIPO = (() => {
        const nuevo = Math.random().toString(36).slice(2, 12);
        try {
            const id = localStorage.getItem("scopepower_equipo") || nuevo;
            localStorage.setItem("scopepower_equipo", id);
            return id;
        } catch (e) { return nuevo; }
    })();
    window.equipoMovil = EQUIPO;
    function pasosPermiso() {
        return (EN_APP
            ? _("Estás en la app instalada, que no tiene barra de direcciones: abre {direccion} en una pestaña de Chrome, toca el icono de la izquierda de la dirección (ⓘ o candado) → Permisos → Ubicación → Permitir, y vuelve a la app.", { direccion: location.origin })
            : _("Toca el icono de la izquierda de la dirección (ⓘ o candado) → Permisos → Ubicación → Permitir."))
            + " " + _("Si ahí ya está permitida, mira en Android: Ajustes → Aplicaciones → Chrome → Permisos → Ubicación → Permitir.");
    }
    function anotarUbicacion(evento) {
        fetch("/observatorio/diagnostico", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ evento, origen: location.origin, segura: window.isSecureContext, app: EN_APP }) }).catch(() => {});
    }
    async function permisoUbicacion() {
        try { return (await navigator.permissions.query({ name: "geolocation" })).state; }   // granted | prompt | denied
        catch (e) { return "desconocido"; }
    }

    // ——— Posición del GPS compartida entre pantallas (localStorage: vale también al reabrir la app) ———
    const CLAVE_GPS = "scopepower_gps", CLAVE_BUSQUEDA = "scopepower_gps_busqueda";
    const PRECISION_BUENA_M = 200;            // basta de sobra para el cielo; con ±200 m el chip de 1 km no se equivoca
    const PRECISION_APROX_M = 2000;           // vale de momento, mientras se afina
    const VIGENCIA_MS = 30 * 60 * 1000;       // pasada media hora se vuelve a mirar (por si el móvil se ha movido)
    const RECIENTE_MS = 5 * 60 * 1000;        // el botón usa sin esperar una posición de hace menos de 5 min
    const BUSQUEDA_MAX_MS = 10 * 60 * 1000;   // sin posición en 10 min se deja de buscar un rato
    const DESCANSO_MS = 5 * 60 * 1000;
    const DISTANCIA_AVISO_KM = 1;
    function leerJSON(clave) { try { return JSON.parse(localStorage.getItem(clave)); } catch (e) { return null; } }
    function guardarJSON(clave, v) { try { localStorage.setItem(clave, JSON.stringify(v)); } catch (e) {} }
    function posicionGuardada(maxEdadMs) {
        const g = leerJSON(CLAVE_GPS);
        const edad = g ? Date.now() - g.t : -1;
        return edad >= 0 && edad < (maxEdadMs || VIGENCIA_MS) ? g : null;
    }
    function posicionBuena(maxEdadMs) {
        const g = posicionGuardada(maxEdadMs);
        return g && g.precision <= PRECISION_BUENA_M ? g : null;
    }
    function recordarPosicion(c) {
        const g = { lat: c.latitude, lon: c.longitude, alt: (c.altitude === null || c.altitude === undefined) ? null : c.altitude,
                    precision: Math.round(c.accuracy || 0), t: Date.now() };
        guardarJSON(CLAVE_GPS, g);
        comprobarPosicionGPS();
        return g;
    }
    function distanciaKm(lat1, lon1, lat2, lon2) {
        const r = Math.PI / 180, dLat = (lat2 - lat1) * r, dLon = (lon2 - lon1) * r;
        const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(dLon / 2) ** 2;
        return 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(a)));
    }
    function textoKm(km) { return km < 10 ? fmtNum(km, 1) + " km" : Math.round(km) + " km"; }

    // Compara el GPS con la ubicación guardada en el PC (llega con /estado-conexion cada 15 s) y pinta el chip.
    // Avisa a las páginas con el evento "posicion-gps" (detail: { km, gps } o { km: null }).
    window.distanciaPosicionGPS = null;
    let rechazo = { t: null, motivo: "" };
    function comprobarPosicionGPS() {
        const g = posicionGuardada(), obs = window.estadoEquipo && window.estadoEquipo.observatorio;
        const chip = document.getElementById("chip-gps");
        let km = null;
        if (g && obs && obs.latitud !== null && obs.longitud !== null) km = distanciaKm(g.lat, g.lon, obs.latitud, obs.longitud);
        // Con una posición aproximada, solo si la distancia es claramente mayor que su error
        const lejos = km !== null && km > Math.max(DISTANCIA_AVISO_KM, 3 * g.precision / 1000);
        window.distanciaPosicionGPS = lejos ? km : null;
        if (chip && !chip.dataset.guardando) {
            chip.hidden = !lejos;
            if (lejos) {
                chip.className = "chip chip-icono chip-warn";
                document.getElementById("chip-gps-texto").textContent = textoKm(km);
                chip.title = _("La ubicación guardada del observatorio está a {km} de donde estás (GPS de este móvil, ±{m} m). Toca para usar la del GPS.",
                    { km: textoKm(km), m: g.precision });
                const sinc = window.estadoEquipo.sincronizar_movil;
                const motivo = sinc && sinc.activado && (sinc.espera_ubicacion || (rechazo.t === g.t && rechazo.motivo));
                if (motivo) chip.title += " " + _("No se ha cambiado sola: {motivo}.", { motivo });
            }
        }
        document.dispatchEvent(new CustomEvent("posicion-gps", { detail: lejos ? { km, gps: g } : { km: null } }));
        return lejos ? km : null;
    }

    // Manda al PC la hora y la posición si hace falta y el PC dice que ahora se puede. Se mira con cada
    // /estado-conexion (15 s) y al llegar una posición: si hay un trabajo en marcha, va al terminar.
    let sincronizando = false;
    // rechazo: la posición (por su hora) que el PC no ha querido, por tener otra mejor; no se repite
    function sincronizarSolo() {
        const e = window.estadoEquipo, sinc = e && e.sincronizar_movil, chip = document.getElementById("chip-gps");
        const km = comprobarPosicionGPS();
        if (!ES_MOVIL || !chip || !sinc || !sinc.activado || sincronizando || chip.dataset.guardando) return;
        const datos = {}, g = posicionGuardada();
        if (window.desfaseHoraPC !== null && Math.abs(window.desfaseHoraPC) >= 60 && !sinc.espera_hora) datos.hora_utc_ms = Date.now();
        if (km && g && !sinc.espera_ubicacion && rechazo.t !== g.t) {
            Object.assign(datos, { latitud: +g.lat.toFixed(6), longitud: +g.lon.toFixed(6), precision_m: g.precision, equipo: EQUIPO });
            if (g.alt !== null) datos.altitud = Math.round(g.alt);
        }
        if (!Object.keys(datos).length) return;
        sincronizando = true;
        fetch("/sincronizar-movil", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) })
            .then(r => r.json())
            .then(d => {
                if (d.rechazo_ubicacion) { rechazo = { t: g.t, motivo: d.rechazo_ubicacion }; comprobarPosicionGPS(); }
                if (d.ubicacion) {
                    window.estadoEquipo.observatorio = { latitud: d.latitud, longitud: d.longitud, altitud: d.altitud };
                    document.dispatchEvent(new CustomEvent("observatorio-cambiado", { detail: d }));
                    comprobarPosicionGPS();
                }
                sincronizando = false;
                if (d.hora && window.refrescarEstadoEquipo) refrescarEstadoEquipo();   // quita el chip del reloj
            })
            .catch(() => { sincronizando = false; });
    }
    document.addEventListener("estado-equipo", () => { sincronizarSolo(); buscarEnSegundoPlano(); });

    // Guarda la posición del GPS como ubicación del observatorio (chip de la cabecera y aviso de Alineación)
    function usarPosicionGPS(ev) {
        if (ev) ev.preventDefault();
        const g = posicionGuardada(), chip = document.getElementById("chip-gps");
        if (!g || (chip && chip.dataset.guardando)) return Promise.resolve(false);
        const datos = { latitud: +g.lat.toFixed(6), longitud: +g.lon.toFixed(6), origen: "gps", precision_m: g.precision, equipo: EQUIPO };
        if (g.alt !== null) datos.altitud = Math.round(g.alt);
        if (chip) { chip.dataset.guardando = "1"; chip.className = "chip chip-icono chip-busy"; }
        return fetch("/observatorio", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) })
            .then(r => r.json())
            .then(d => {
                if (!d.ok) throw new Error(d.error || _("No se pudo guardar"));
                if (window.estadoEquipo) window.estadoEquipo.observatorio = { latitud: d.latitud, longitud: d.longitud, altitud: d.altitud };
                document.dispatchEvent(new CustomEvent("observatorio-cambiado", { detail: d }));   // Configuración repinta sus campos
                if (chip) {
                    chip.className = "chip chip-icono chip-ok";
                    document.getElementById("chip-gps-texto").textContent = _("Guardada");
                    chip.title = _("Ubicación del observatorio cambiada a la del GPS de este móvil.");
                    comprobarPosicionGPS();   // quita ya los avisos de las páginas (el chip se queda 3 s en «Guardada»)
                    setTimeout(() => { delete chip.dataset.guardando; comprobarPosicionGPS(); }, 3000);
                } else comprobarPosicionGPS();
                return true;
            })
            .catch(err => {
                if (chip) {
                    delete chip.dataset.guardando;
                    comprobarPosicionGPS();
                    chip.className = "chip chip-icono chip-err";
                    chip.title = _("No se pudo guardar la ubicación: {e}", { e: err.message || err });
                }
                return false;
            });
    }
    window.usarPosicionGPS = usarPosicionGPS;

    // Escucha el GPS sin preguntar nada: solo si el permiso ya está concedido (si no, Chrome sacaría su
    // pregunta al abrir cualquier pantalla). Con la pantalla apagada o la app en segundo plano Chrome la
    // pausa sola. Se detiene en cuanto hay una posición buena, para no gastar batería.
    let buscando = false;
    async function buscarEnSegundoPlano() {
        if (buscando) return;
        buscando = true;
        try { buscando = await empezarBusqueda(); } catch (e) { buscando = false; }
    }
    // true si se queda escuchando al GPS
    async function empezarBusqueda() {
        if (!ES_MOVIL || !navigator.geolocation || !window.isSecureContext || !document.getElementById("chip-gps")) return false;
        if (posicionBuena()) return false;
        if (await permisoUbicacion() !== "granted") return false;
        let b = leerJSON(CLAVE_BUSQUEDA);
        if (!b || Date.now() < b.inicio || Date.now() - b.inicio > BUSQUEDA_MAX_MS + DESCANSO_MS) { b = { inicio: Date.now() }; guardarJSON(CLAVE_BUSQUEDA, b); }
        if (b.rendido) return false;
        const restante = BUSQUEDA_MAX_MS - (Date.now() - b.inicio);
        let id = null, fin = null;
        const parar = () => { if (id !== null) navigator.geolocation.clearWatch(id); id = null; clearTimeout(fin); buscando = false; };
        const rendirse = () => {
            parar();
            const bb = leerJSON(CLAVE_BUSQUEDA) || b;
            if (!bb.rendido) {
                bb.rendido = true; guardarJSON(CLAVE_BUSQUEDA, bb);
                anotarUbicacion(`en segundo plano: sin posición del GPS en ${Math.round(BUSQUEDA_MAX_MS / 60000)} min (se vuelve a probar en ${Math.round(DESCANSO_MS / 60000)} min)`);
            }
        };
        if (restante <= 0) { rendirse(); return false; }
        fin = setTimeout(rendirse, restante);
        id = navigator.geolocation.watchPosition(pos => {
            if (posicionBuena()) { parar(); sincronizarSolo(); return; }   // la consiguió otra pantalla o el botón
            const precision = pos.coords.accuracy || 1e9, antes = posicionGuardada();
            if (precision > PRECISION_BUENA_M) {                            // sigue afinando
                if (precision <= PRECISION_APROX_M && (!antes || precision < antes.precision)) {
                    recordarPosicion(pos.coords);
                    sincronizarSolo();
                }
                return;
            }
            parar();
            recordarPosicion(pos.coords);
            const km = comprobarPosicionGPS();
            const obs = window.estadoEquipo && window.estadoEquipo.observatorio;
            const kmTexto = (obs ? distanciaKm(pos.coords.latitude, pos.coords.longitude, obs.latitud, obs.longitud) : null);
            anotarUbicacion(`en segundo plano: posición recibida (precisión ${Math.round(pos.coords.accuracy || 0)} m, `
                + `${Math.round((Date.now() - b.inicio) / 1000)} s desde que se empezó a buscar)`
                + (kmTexto === null ? "" : `, a ${kmTexto.toFixed(1)} km de la ubicación guardada` + (km ? ": hay que cambiarla" : "")));
            sincronizarSolo();
        }, err => {
            if (err.code === err.PERMISSION_DENIED) parar();    // los demás errores son pasajeros: watchPosition sigue
        }, { enableHighAccuracy: true, maximumAge: 60000 });
        return true;
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", buscarEnSegundoPlano);
    else buscarEnSegundoPlano();

    // ——— Botón «Usar la ubicación de este móvil» ———
    async function pedirUbicacionMovil({ alEstado, alPosicion }) {
        const girando = t => alEstado("girando", t);
        const fallo = t => alEstado("error", t);
        if (!navigator.geolocation) { fallo(_("Este navegador no da la ubicación.")); anotarUbicacion("navegador sin geolocalización"); return; }
        if (!window.isSecureContext) {
            // Por http Chrome ni pregunta: se explica cómo declarar la dirección como segura
            fallo(_("El navegador no da la ubicación en esta dirección (http)."));
            if (typeof mostrarModalVoz === "function") mostrarModalVoz("ubicacion");
            anotarUbicacion("dirección http no declarada segura en Chrome: no se pide");
            return;
        }
        // Si el GPS en segundo plano ya la tiene, sin esperar
        const reciente = posicionBuena(RECIENTE_MS);
        if (reciente) {
            anotarUbicacion(`se usa la posición del GPS en segundo plano (precisión ${reciente.precision} m, de hace ${Math.round((Date.now() - reciente.t) / 1000)} s)`);
            alPosicion({ latitude: reciente.lat, longitude: reciente.lon, altitude: reciente.alt, accuracy: reciente.precision });
            return;
        }
        const permiso = await permisoUbicacion();
        anotarUbicacion("se pide la posición; permiso de Chrome: " + permiso);
        if (permiso === "denied") { fallo(_("Chrome tiene bloqueada la ubicación para esta dirección.") + " " + pasosPermiso()); return; }
        const textoEspera = s => _("Buscando la posición con el GPS del móvil ({s} s)...", { s })
            + " " + _("Sin Internet el GPS puede tardar unos minutos en encontrar los satélites: mejor al aire libre y con la pantalla encendida. Puedes seguir usando la app mientras tanto.");
        girando(textoEspera(0) + (permiso === "prompt" ? " " + _("Si Chrome pregunta, elige <b>Permitir</b>.") : ""));
        let terminado = false;
        const inicio = Date.now();
        const acabar = () => { terminado = true; clearInterval(vigilanteUbicacion); vigilanteUbicacion = null; };
        clearInterval(vigilanteUbicacion);
        vigilanteUbicacion = setInterval(async () => {
            if (terminado) return;
            const s = Math.round((Date.now() - inicio) / 1000), p = await permisoUbicacion();
            // El segundo plano puede conseguirla antes (otra petición del mismo GPS)
            const g = posicionBuena(RECIENTE_MS);
            if (g && g.t >= inicio) {
                acabar();
                anotarUbicacion(`posición recibida por el GPS en segundo plano (precisión ${g.precision} m, en ${s} s)`);
                alPosicion({ latitude: g.lat, longitude: g.lon, altitude: g.alt, accuracy: g.precision });
                return;
            }
            if (s >= ESPERA_MAXIMA_S) {
                acabar();
                fallo(_("Chrome no ha dado la posición en {s} s (permiso: {permiso}).", { s: ESPERA_MAXIMA_S, permiso: p }) + " " + (p === "granted"
                    ? _("El GPS no encuentra señal: sal al aire libre y comprueba que la ubicación de Android está activada.")
                    : pasosPermiso()));
                anotarUbicacion(`sin respuesta en ${ESPERA_MAXIMA_S} s; permiso de Chrome: ${p}`);
            } else if (s >= ESPERA_AVISO_S && p === "prompt") {
                girando(_("Chrome está esperando a que permitas la ubicación, pero no ha enseñado la pregunta.") + " " + pasosPermiso());
            } else {
                girando(textoEspera(s));
            }
        }, 2000);
        navigator.geolocation.getCurrentPosition(pos => {
            if (terminado) return;
            acabar();
            const c = pos.coords;
            recordarPosicion(c);
            anotarUbicacion(`posición recibida (precisión ${Math.round(c.accuracy || 0)} m, en ${Math.round((Date.now() - inicio) / 1000)} s)`);
            alPosicion(c);
        }, err => {
            if (terminado) return;
            acabar();
            anotarUbicacion(`error ${err.code} (${err.message || "sin mensaje"})`);
            if (err.code === err.PERMISSION_DENIED) fallo(_("Chrome no ha dado permiso para la ubicación.") + " " + pasosPermiso());
            else if (err.code === err.TIMEOUT) fallo(_("El GPS no ha encontrado la posición en {min} minutos. Sin Internet el primer arranque puede tardar más: déjalo al aire libre con la pantalla encendida y vuelve a probar, o escribe la posición a mano.", { min: Math.round(ESPERA_GPS_S / 60) }));
            else fallo(_("No se pudo obtener la posición: {e}", { e: err.message }));
        }, { enableHighAccuracy: true, timeout: ESPERA_GPS_S * 1000, maximumAge: 60000 });
    }
    window.pedirUbicacionMovil = pedirUbicacionMovil;
})();
