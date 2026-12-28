// static/js/plan.js — Plan de la noche (ver plan_sesion.py y el panel "Plan de la noche" de Apilado).
//
// Dos cosas:
//   - anadirAlPlan(objeto, boton): botón "Añadir al plan" del planetario, de Esta noche y del panel.
//   - El objeto global Plan: lista, cronograma, ajustes y control del plan en la pantalla de Apilado.
//     Solo se activa si la página tiene el panel (#panel-plan). apilado.html le pasa el estado del
//     plan en cada sondeo con Plan.actualizarEstado(estado.plan).
//
// Sin sintaxis moderna (?. ?? campos de clase): la tableta de campo lleva un Chrome antiguo.

(function () {
    function post(url, cuerpo) {
        var opciones = { method: "POST", headers: { "Content-Type": "application/json" } };
        if (cuerpo !== undefined) opciones.body = JSON.stringify(cuerpo);
        return fetch(url, opciones).then(function (r) {
            return r.json().then(function (d) { d._status = r.status; return d; });
        });
    }

    // objeto: {nombre, ra (horas), dec (grados), tipo}; ra/dec opcionales (el servidor resuelve el nombre).
    // Con varios planes guardados, un menú junto al botón pregunta a cuál va (el activo, el primero).
    window.anadirAlPlan = function (objeto, boton) {
        if (!boton) return enviarAlPlan(objeto, null, null);
        return fetch("/plan/planes").then(function (r) { return r.json(); }).then(function (d) {
            var opciones = (d.planes || []).map(function (p) { return { nombre: p.nombre, activo: p.activo, total: p.total }; });
            if (!d.activo) opciones.unshift({ nombre: "", activo: true, etiqueta: _("Plan sin nombre") });
            if (opciones.length <= 1) return enviarAlPlan(objeto, boton, null);
            return elegirPlanDestino(boton, opciones).then(function (o) {
                if (!o) return { ok: false, cancelado: true };
                return enviarAlPlan(objeto, boton, o.activo ? null : o.nombre);
            });
        }).catch(function () { return enviarAlPlan(objeto, boton, null); });
    };

    function elegirPlanDestino(boton, opciones) {
        return new Promise(function (resolver) {
            var viejo = document.getElementById("menu-planes");
            if (viejo) viejo.remove();
            var menu = document.createElement("div");
            menu.id = "menu-planes";
            menu.className = "menu-planes";
            menu.setAttribute("role", "menu");
            var titulo = document.createElement("div");
            titulo.className = "menu-planes-titulo";
            titulo.textContent = _("¿A qué plan?");
            menu.appendChild(titulo);
            var cerrar = function (valor) {
                menu.remove();
                document.removeEventListener("click", fuera, true);
                document.removeEventListener("keydown", tecla, true);
                resolver(valor);
            };
            opciones.forEach(function (o) {
                var b = document.createElement("button");
                b.type = "button";
                b.setAttribute("role", "menuitem");
                b.textContent = (o.etiqueta || o.nombre) + (o.total !== undefined ? " · " + o.total : "") + (o.activo ? " · " + _("el de ahora") : "");
                if (o.activo) b.className = "activo";
                b.onclick = function (ev) { ev.stopPropagation(); cerrar(o); };
                menu.appendChild(b);
            });
            var fuera = function (ev) { if (!menu.contains(ev.target)) { ev.stopPropagation(); ev.preventDefault(); cerrar(null); } };
            var tecla = function (ev) { if (ev.key === "Escape") cerrar(null); };
            document.body.appendChild(menu);
            var r = boton.getBoundingClientRect(), ancho = menu.offsetWidth, alto = menu.offsetHeight;
            var x = Math.max(8, Math.min(window.innerWidth - ancho - 8, r.left));
            var y = r.bottom + 6 + alto > window.innerHeight ? Math.max(8, r.top - alto - 6) : r.bottom + 6;
            menu.style.left = x + "px";
            menu.style.top = y + "px";
            setTimeout(function () {
                document.addEventListener("click", fuera, true);
                document.addEventListener("keydown", tecla, true);
            }, 0);
        });
    }

    function enviarAlPlan(objeto, boton, nombrePlan) {
        var texto = boton ? boton.innerHTML : "";
        if (boton) { boton.disabled = true; }
        var cuerpo = { nombre: objeto.nombre };
        if (objeto.ra !== undefined && objeto.ra !== null && objeto.dec !== undefined && objeto.dec !== null) {
            cuerpo.ra = objeto.ra; cuerpo.dec = objeto.dec;
        }
        if (objeto.tipo) cuerpo.tipo = objeto.tipo;
        if (objeto.giro !== undefined && objeto.giro !== null) cuerpo.giro = objeto.giro;
        if (objeto.fotos) cuerpo.fotos = objeto.fotos;
        if (objeto.mosaico) cuerpo.mosaico = objeto.mosaico;
        if (nombrePlan) cuerpo.plan = nombrePlan;
        return post("/plan/objetos", cuerpo).then(function (d) {
            if (boton) {
                boton.disabled = false;
                if (d.ok && d.duplicado === "actualizado") boton.innerHTML = d.plan ? _("✅ Cambiado en «{plan}»", { plan: d.plan }) : _("✅ Cambiado en el plan");
                else if (d.ok && d.plan) boton.innerHTML = d.duplicado ? _("Ya estaba en «{plan}»", { plan: d.plan }) : _("✅ Añadido a «{plan}» ({n})", { plan: d.plan, n: d.total });
                else if (d.ok) boton.innerHTML = d.duplicado ? _("Ya estaba en el plan") : _("✅ Añadido al plan ({n})", { n: d.total });
                else boton.innerHTML = "⚠️ " + (d.error || _("No se pudo añadir"));
                setTimeout(function () { boton.innerHTML = texto; }, 2500);
            }
            return d;
        }).catch(function (e) {
            if (boton) { boton.disabled = false; boton.innerHTML = _("⚠️ Sin conexión"); setTimeout(function () { boton.innerHTML = texto; }, 2500); }
            return { ok: false, error: String(e) };
        });
    }

    if (!document.getElementById("panel-plan")) return;

    var Plan = window.Plan = {};
    var $ = function (id) { return document.getElementById(id); };
    var datos = null;              // respuesta de GET /plan
    var estado = null;             // estado del trabajo (de /estado-apilado o de /plan)
    var versionLista = null;
    var versionEstado = null;
    var modalId = null;            // objeto abierto en el modal
    var timerSugerir = null;
    var timerNoche = null;
    var cargando = false;
    var iconos = { "Galaxia": "🌌", "Nebulosa": "☁️", "Nebulosa planetaria": "💍", "Cúmulo abierto": "✨", "Cúmulo globular": "🔮",
                   "Resto de supernova": "💥", "Planeta": "🪐", "Luna": "🌙", "Nebulosa oscura": "🐴", "Cometa": "☄️", "Asteroide": "🪨" };
    var fases = { esperando: _("esperando"), goto: _("moviendo el telescopio"), centrando: _("centrando"), apilando: _("apilando"),
                  guardando: _("guardando en la galería"), mosaico: _("haciendo el mosaico"), pausado: _("en pausa"), terminado: _("terminado") };

    function icono(tipo) {
        if (!tipo) return "🔭";
        for (var k in iconos) if (tipo.indexOf(k) === 0) return iconos[k];
        return "🔭";
    }
    function esc(t) { return String(t === undefined || t === null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/[>]/g, "&gt;").replace(/"/g, "&quot;"); }
    function error(t) { $("plan-error").textContent = t ? "⚠️ " + t : ""; }
    function porId(id) {
        if (!datos) return null;
        for (var i = 0; i < datos.objetos.length; i++) if (datos.objetos[i].id === id) return datos.objetos[i];
        return null;
    }
    // «🧩 mosaico 2×2 (20 fotos por tesela)»: las fotos del objeto son las de cada tesela
    function textoMosaico(o) {
        return _("🧩 mosaico {rejilla}, solape {s} %", { rejilla: o.mosaico.filas + "×" + o.mosaico.columnas, s: Math.round(o.mosaico.solape_pct) }) +
            " · " + ngettext("{n} foto por tesela", "{n} fotos por tesela", o.fotos);
    }
    function textoZoom(z) { return z ? _("{p} % del campo", { p: 100 - z }) : _("campo entero"); }
    function fotos(n) { return ngettext("{n} foto", "{n} fotos", n); }

    // ——— Carga y pintado ———
    Plan.cargar = function () {
        if (cargando) return Promise.resolve();
        cargando = true;
        return fetch("/plan").then(function (r) { return r.json(); }).then(function (d) {
            cargando = false;
            if (d.error) { error(_("No se pudo calcular el plan: {e}", { e: d.error })); }
            datos = d;
            versionLista = d.version_lista;
            estado = d.estado;
            pintarLista();
            pintarMiniAlturas();
            pintarPlanes();
            pintarAjustes();
            pintarEstado();
            if ($("modal-noche").classList.contains("abierto")) pintarNoche();
            if (modalId) rellenarModal();
        }).catch(function (e) { cargando = false; console.warn("Plan:", e); });
    };

    // Desde el sondeo de Apilado (cada 2 s): estado ligero; la lista se recarga solo cuando cambia
    Plan.actualizarEstado = function (p) {
        if (!p) return;
        var recargar = (p.version_lista !== versionLista) || (p.version_estado !== versionEstado && p.en_curso === false && estado && estado.en_curso);
        estado = p;
        versionEstado = p.version_estado;
        pintarEstado();
        if (recargar) Plan.cargar();
    };
    Plan.enCurso = function () { return !!(estado && estado.en_curso); };
    Plan.pausado = function () { return !!(estado && estado.pausado); };
    Plan.textoCabecera = function () {
        if (!estado || !estado.en_curso) return "";
        var o = estado.objeto;
        var t = _("🗓️ Plan de la noche");
        if (o) t += " · " + o.nombre + (estado.fase === "apilando" ? " " + o.fotos + "/" + o.fotos_objetivo : "");
        t += " · " + (estado.pausado ? _("en pausa") : (fases[estado.fase] || estado.fase));
        if (estado.fase === "esperando" && estado.espera_hasta && !estado.pausado) t += " " + _("hasta las {hora}", { hora: estado.espera_hasta });
        return t;
    };

    function pintarEstado() {
        var enCurso = !!(estado && estado.en_curso);
        var pausado = !!(estado && estado.pausado);
        $("plan-btn-empezar").hidden = enCurso;
        $("plan-btn-pausar").hidden = !enCurso || pausado;
        $("plan-btn-reanudar").hidden = !enCurso || !pausado;
        $("plan-btn-saltar").hidden = !enCurso || !(estado.objeto);
        $("plan-btn-detener").hidden = !enCurso;
        if ($("plan-elegido")) $("plan-elegido").disabled = enCurso;
        var caja = $("plan-estado");
        var r = datos ? datos.resumen : null;
        var nTramos = datos && datos.programa ? datos.programa.tramos.length : 0;
        if (enCurso) {
            var o = estado.objeto;
            var linea = "<b>" + esc(o ? o.nombre : "") + "</b> · " + esc(pausado ? _("en pausa") : (fases[estado.fase] || estado.fase));
            if (estado.fase === "esperando" && estado.espera_hasta) linea = "⏳ " + esc(estado.mensaje || _("Esperando")) ;
            var html = "<div>" + linea + "</div>";
            if (o && o.fotos_objetivo) {
                var pct = Math.min(100, Math.round(100 * (o.fotos || 0) / o.fotos_objetivo));
                html += '<div class="progress"><div class="progress-bar" style="width:' + pct + '%"></div></div>';
                html += '<div class="texto-2">' + _("{n} de {total} fotos apiladas", { n: o.fotos || 0, total: o.fotos_objetivo });
                var obj = porId(o.id);
                if (obj && obj.vis && obj.vis.hasta) html += " · " + _("visible hasta las {hora}", { hora: esc(obj.vis.hasta) });
                html += "</div>";
            }
            var ult = estado.eventos && estado.eventos.length ? estado.eventos[estado.eventos.length - 1] : null;
            if (ult && (!o || ult.texto !== estado.mensaje || estado.fase === "esperando")) html += '<div class="texto-3 plan-evento">' + esc(ult.hora) + " " + esc(ult.texto) + "</div>";
            html += '<div class="texto-3 plan-evento">' + _("{n} hechos esta noche", { n: estado.hechos_noche }) + (datos && datos.programa && datos.programa.fin_previsto ? " · " + _("termina hacia las {hora}", { hora: esc(datos.programa.fin_previsto) }) : "") + "</div>";
            caja.innerHTML = html;
            caja.hidden = false;
            $("plan-sub").textContent = (o ? o.nombre + " · " : "") + (pausado ? _("en pausa") : (fases[estado.fase] || "")) + (o && estado.fase === "apilando" ? " " + o.fotos + "/" + o.fotos_objetivo : "");
        } else {
            var ultimo = estado && estado.eventos && estado.eventos.length ? estado.eventos[estado.eventos.length - 1] : null;
            if (ultimo && estado.fase === "terminado") {
                caja.innerHTML = '<div class="texto-2">' + esc(ultimo.hora) + " " + esc(ultimo.texto) + "</div>";
                caja.hidden = false;
            } else caja.hidden = true;
            if (r) {
                var partes = [];
                if (r.hechos) partes.push(_("{n} hechos", { n: r.hechos }));
                partes.push(_("{n} pendientes", { n: r.pendientes }));
                if (nTramos) partes.push(_("{n} esta noche", { n: nTramos }));
                $("plan-sub").textContent = r.total ? partes.join(" · ") : "";
            }
        }
    }

    function filaObjeto(o, contexto) {
        var li = document.createElement("li");
        li.className = "plan-fila estado-" + o.estado + (o.activo === false ? " desactivado" : "");
        li.dataset.id = o.id;
        var chip = "", detalle = [], motivo = "";
        var v = o.vis || {};
        var p = o.previsto;
        if (o.estado === "en_curso") {
            var f = estado && estado.objeto && estado.objeto.id === o.id ? estado.objeto.fotos : 0;
            chip = '<span class="chip chip-warn chip-busy"><span class="dot"></span>' + (o.mosaico
                ? _("teselas {n}/{total}", { n: f, total: o.mosaico.filas * o.mosaico.columnas })
                : _("en curso {n}/{total}", { n: f, total: o.fotos })) + "</span>";
        } else if (o.estado === "hecho") {
            chip = '<span class="chip chip-ok">' + _("hecho") + '</span>';
            if (o.resultado) detalle.push(esc(o.resultado.fecha || "") + (o.resultado.teselas ? " · " + _("{t} teselas", { t: o.resultado.teselas })
                                                                          : o.resultado.fotos ? " · " + fotos(o.resultado.fotos) : ""));
        } else if (contexto === "noche" && p && p.programado) {
            chip = '<span class="chip ' + (o.prioritario ? "chip-warn" : "chip-info") + '">' + (o.prioritario ? "⭐ " : "") + esc(p.inicio) + "–" + esc(p.fin) + "</span>";
        } else if (o.activo === false) {
            chip = '<span class="chip">' + _("desactivado") + '</span>';
        } else if (o.estado === "error") {
            chip = '<span class="chip chip-err">' + _("error") + '</span>';
            motivo = o.motivo;
        } else {
            chip = '<span class="chip">' + _("otra noche") + '</span>';
            motivo = p ? p.motivo : (o.motivo || "");
        }
        var ajustes = (o.mosaico ? textoMosaico(o) : fotos(o.fotos)) + " · " + textoZoom(o.zoom) + (o.exposicion ? " · " + o.exposicion + " s" : "") +
            (o.giro !== null && o.giro !== undefined ? " · ↻ " + Math.round(o.giro) + "°" : "");
        if (o.resultado && o.resultado.parcial && o.estado !== "hecho") motivo = (motivo ? motivo + " · " : "") + ngettext("guardado parcial de {n} foto", "guardado parcial de {n} fotos", o.resultado.fotos);
        if (o.estado !== "hecho" && v.alt_ahora !== undefined && contexto !== "hechos") {
            if (v.visible_ahora) detalle.push(_("ahora a {alt}°", { alt: v.alt_ahora }) + (v.hasta ? " · " + _("hasta las {hora}", { hora: esc(v.hasta) }) : ""));
            else if (v.sube && v.desde) detalle.push((v.desde_el_anochecer ? _("desde el anochecer") : _("sube a las {hora}", { hora: esc(v.desde) })) + (v.hasta ? " " + _("hasta las {hora}", { hora: esc(v.hasta) }) : ""));
        }
        li.innerHTML = '<span class="plan-ico">' + icono(o.tipo) + '</span>' +
            '<div class="plan-texto"><div class="plan-nombre">' + (o.prioritario && !(p && p.programado && contexto === "noche") ? "⭐ " : "") + esc(o.nombre) + (o.tipo ? ' <span class="texto-3 plan-tipo">' + esc(_(o.tipo)) + "</span>" : "") + "</div>" +
            '<div class="plan-detalle">' + esc(ajustes) + (detalle.length ? " · " + detalle.join(" · ") : "") + "</div>" +
            (motivo ? '<div class="plan-motivo">' + esc(motivo) + "</div>" : "") + "</div>" +
            '<div class="plan-chip">' + chip + (o.estado !== "hecho" && !o.dinamico ? '<div class="plan-mini" data-id="' + esc(o.id) + '"></div>' : "") + "</div>" +
            (o.estado !== "hecho" ? '<label class="switch plan-activo" title="' + esc(o.activo === false ? _("Desactivado: el plan se lo salta. Tócalo para activarlo")
                                                                                                   : _("Activo: el plan lo fotografía. Tócalo para saltártelo sin borrarlo")) +
                                     '"><input type="checkbox"' + (o.activo === false ? "" : " checked") + (o.estado === "en_curso" ? " disabled" : "") + "></label>" : "");
        li.onclick = function () { abrirObjeto(o.id); };
        var interruptor = li.querySelector(".plan-activo");
        if (interruptor) {
            interruptor.onclick = function (ev) { ev.stopPropagation(); };
            interruptor.querySelector("input").onchange = function (ev) {
                post("/plan/objetos/" + o.id, { activo: ev.target.checked }).then(function (d) { if (!d.ok) error(d.error); else Plan.cargar(); });
            };
        }
        return li;
    }

    function seccion(titulo, extra) {
        var li = document.createElement("li");
        li.className = "plan-seccion";
        li.innerHTML = "<span>" + esc(titulo) + "</span>" + (extra ? "<span>" + esc(extra) + "</span>" : "");
        return li;
    }

    // ——— Altura de cada objeto esta noche, debajo de su hora (static/js/altura_noche.js) ———
    // El módulo se carga la primera vez; la franja que el plan le reserva va resaltada
    var moduloAltura = null;
    function pintarMiniAlturas() {
        if (!datos || !datos.lugar) return;
        var cajas = document.querySelectorAll("#plan-lista .plan-mini");
        if (!cajas.length) return;
        if (!moduloAltura) moduloAltura = import("/static/js/altura_noche.js");
        moduloAltura.then(function (m) {
            var obs = { latitudeDeg: datos.lugar.lat, longitudeDeg: datos.lugar.lon, elevationM: datos.lugar.alt };
            var ahora = datos.ahora_ms || Date.now();
            var minima = datos.altura_efectiva || 0;
            for (var i = 0; i < cajas.length; i++) {
                var o = porId(cajas[i].dataset.id);
                if (!o) continue;
                var p = o.previsto;
                var tramo = p && p.programado && p.inicio_ms ? { inicioMs: p.inicio_ms, finMs: p.fin_ms } : null;
                try { m.miniAltura(cajas[i], { raDeg: o.ra_h * 15, decDeg: o.dec_deg }, obs, ahora, minima, tramo); }
                catch (e) { console.warn("Plan: altura", e); }
            }
        }).catch(function (e) { console.warn("Plan: no se pudo cargar el gráfico de altura", e); });
    }

    // ——— Varios planes con nombre ———
    function pintarPlanes() {
        var sel = $("plan-elegido");
        if (!datos || !sel) return;
        var planes = datos.planes || [];
        var html = "";
        if (!datos.nombre) html += '<option value="" selected>' + esc(_("Plan sin nombre") + " · " + datos.objetos.length) + "</option>";
        planes.forEach(function (p) {
            html += '<option value="' + esc(p.nombre) + '"' + (p.activo ? " selected" : "") + ">" +
                esc(p.nombre + " · " + p.hechos + "/" + p.total) + "</option>";
        });
        sel.innerHTML = html;
        sel.title = _("Planes guardados: elige cuál lanzar") + " (" + _("hechos/total") + ")";
        sel.disabled = Plan.enCurso();
        $("plan-btn-borrar-plan").hidden = !datos.nombre;
    }
    function accionPlan(accion, cuerpo) {
        return post("/plan/planes/" + accion, cuerpo).then(function (d) {
            if (!d.ok) error(d.error); else error("");
            Plan.cargar();
            return d;
        });
    }
    function pedirNombre(texto, valor) {
        var n = prompt(texto, valor || "");
        return n === null ? null : n.trim();
    }
    // Antes de dejar un plan sin nombre con objetos, se le pone nombre para no perderlo
    function asegurarGuardado() {
        if (!datos || datos.nombre || !datos.objetos.length) return Promise.resolve(true);
        var n = pedirNombre(_("El plan de ahora no tiene nombre. ¿Cómo lo guardo?"), "");
        if (!n) return Promise.resolve(false);
        return accionPlan("nombrar", { nombre: n }).then(function (d) { return !!d.ok; });
    }
    Plan.elegirPlan = function (sel) {
        var nombre = sel.value;
        if (!nombre) return;
        asegurarGuardado().then(function (ok) {
            if (!ok) { pintarPlanes(); return; }
            accionPlan("abrir", { nombre: nombre });
        });
    };
    Plan.nuevoPlan = function () {
        asegurarGuardado().then(function (ok) {
            if (!ok) return;
            var n = pedirNombre(_("Nombre del plan nuevo (p. ej. «Cisne en verano» o «Burbuja y M52»):"), "");
            if (n) accionPlan("nuevo", { nombre: n });
        });
    };
    Plan.nombrarPlan = function () {
        var n = pedirNombre(_("Nombre de este plan:"), datos ? datos.nombre : "");
        if (n) accionPlan("nombrar", { nombre: n });
    };
    Plan.borrarPlan = function () {
        if (!datos || !datos.nombre) return;
        if (!confirm(_("¿Borrar el plan guardado «{nombre}»? Sus objetos siguen en pantalla como plan sin nombre hasta que cambies de plan.", { nombre: datos.nombre }))) return;
        accionPlan("borrar", { nombre: datos.nombre });
    };

    function pintarLista() {
        var ul = $("plan-lista");
        ul.innerHTML = "";
        if (!datos) return;
        var objetos = datos.objetos;
        $("plan-vacio").hidden = objetos.length > 0;
        if (!objetos.length) return;
        var orden = {};
        datos.programa.tramos.forEach(function (t, i) { orden[t.id] = i; });
        var noche = [], otra = [], hechos = [], apagados = [];
        objetos.forEach(function (o) {
            if (o.estado === "hecho") hechos.push(o);
            else if (o.activo === false && o.estado !== "en_curso") apagados.push(o);
            else if (o.estado === "en_curso" || (o.previsto && o.previsto.programado)) noche.push(o);
            else otra.push(o);
        });
        noche.sort(function (a, b) {
            if (a.estado === "en_curso") return -1;
            if (b.estado === "en_curso") return 1;
            return (orden[a.id] || 0) - (orden[b.id] || 0);
        });
        var ahora = datos.de_noche ? (datos.ajustes.probar_de_dia ? _("modo prueba") : "") : (datos.noche_desde ? _("anochece a las {hora}", { hora: datos.noche_desde }) : "");
        if (noche.length) {
            ul.appendChild(seccion(_("Esta noche"), ahora || (datos.programa.fin_previsto ? _("hasta las {hora}", { hora: datos.programa.fin_previsto }) : "")));
            noche.forEach(function (o) { ul.appendChild(filaObjeto(o, "noche")); });
        }
        if (otra.length) {
            ul.appendChild(seccion(_("Otra noche"), otra.length + ""));
            otra.forEach(function (o) { ul.appendChild(filaObjeto(o, "otra")); });
        }
        if (apagados.length) {
            ul.appendChild(seccion(_("Desactivados"), apagados.length + ""));
            apagados.forEach(function (o) { ul.appendChild(filaObjeto(o, "apagados")); });
        }
        if (hechos.length) {
            ul.appendChild(seccion(_("Hechos"), _("{n} de {total}", { n: hechos.length, total: objetos.length })));
            hechos.forEach(function (o) { ul.appendChild(filaObjeto(o, "hechos")); });
        }
    }

    function pintarAjustes() {
        if (!datos) return;
        var a = datos.ajustes;
        $("plan-aj-altura").value = a.altura_minima;
        $("plan-aj-fotos").value = a.fotos_por_defecto;
        $("plan-aj-zoom").value = a.zoom_por_defecto;
        $("plan-aj-minutos").value = a.minutos_sin_fotos;
        $("plan-aj-dark").checked = a.usar_dark;
        $("plan-aj-centrar").checked = a.centrar;
        $("plan-aj-crepusculo").value = a.crepusculo;
        $("plan-aj-probar").checked = !!a.probar_de_dia;
        var nota = _("Altura mínima efectiva: {alt}°", { alt: datos.altura_efectiva });
        if (datos.altura_general > a.altura_minima) nota += " " + _("(la general de config.ini es {alt}°)", { alt: datos.altura_general });
        nota += " · " + _("noche de {desde} a {hasta}", { desde: datos.noche_desde, hasta: datos.noche_hasta }) + " · " +
                _("{s} s por foto apilada con {exp} s de exposición", { s: datos.tiempo_por_foto_s, exp: datos.exposicion_config });
        if (a.probar_de_dia) nota = _("⚠️ MODO PRUEBA: la noche empieza ahora y dura 6 h. Desactívalo antes de una sesión real.") + " " + nota;
        $("plan-aj-nota").textContent = nota;
    }

    Plan.guardarAjustes = function () {
        var cuerpo = {
            altura_minima: parseFloat($("plan-aj-altura").value), fotos_por_defecto: parseInt($("plan-aj-fotos").value),
            zoom_por_defecto: parseInt($("plan-aj-zoom").value), minutos_sin_fotos: parseInt($("plan-aj-minutos").value),
            usar_dark: $("plan-aj-dark").checked, centrar: $("plan-aj-centrar").checked, crepusculo: $("plan-aj-crepusculo").value,
            probar_de_dia: $("plan-aj-probar").checked
        };
        post("/plan/ajustes", cuerpo).then(function (d) { if (!d.ok) error(d.error); else { error(""); Plan.cargar(); } });
    };

    // ——— Control ———
    Plan.iniciar = function () {
        error("");
        post("/plan/iniciar").then(function (d) { if (!d.ok) error(d.error); else { estado = d.estado; pintarEstado(); Plan.cargar(); } });
    };
    Plan.pausar = function () { return post("/plan/pausar").then(function (d) { if (d.ok) { estado = d.estado; pintarEstado(); } else error(d.error); }); };
    Plan.reanudar = function () { return post("/plan/reanudar").then(function (d) { if (d.ok) { estado = d.estado; pintarEstado(); } else error(d.error); }); };
    Plan.saltar = function () {
        if (!confirm(_("¿Saltar el objeto actual? Si ya tiene fotos apiladas se guardan y el objeto queda pendiente para otra noche."))) return;
        post("/plan/saltar").then(function (d) { if (!d.ok) error(d.error); });
    };
    Plan.detener = function (sinConfirmar) {
        if (!sinConfirmar && !confirm(_("¿Detener el plan? Lo apilado del objeto actual se guarda en la galería y el objeto queda pendiente."))) return Promise.resolve(false);
        return post("/plan/detener").then(function (d) { if (!d.ok) error(d.error); else { estado = d.estado; pintarEstado(); } return d.ok; });
    };

    // ——— Añadir, buscar, importar ———
    Plan.anadirNombre = function (nombre, extra) {
        error("");
        var cuerpo = extra || {};
        cuerpo.nombre = nombre;
        $("plan-buscar").disabled = true;
        return post("/plan/objetos", cuerpo).then(function (d) {
            $("plan-buscar").disabled = false;
            if (!d.ok) { error(d.error || _("No se pudo añadir")); return; }
            $("plan-buscar").value = "";
            $("plan-sugerencias").hidden = true;
            if (d.duplicado) error(_("{nombre} ya estaba en el plan", { nombre: d.objeto.nombre }));
            Plan.cargar();
        }).catch(function () { $("plan-buscar").disabled = false; error(_("Sin conexión")); });
    };
    function sugerir() {
        var q = $("plan-buscar").value.trim();
        var caja = $("plan-sugerencias");
        clearTimeout(timerSugerir);
        if (q.replace(/[*?]/g, "").length < 2) { caja.hidden = true; return; }
        timerSugerir = setTimeout(function () {
            fetch("/buscar-objetos?q=" + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(function (d) {
                caja.innerHTML = "";
                if (!d.resultados.length) {
                    caja.innerHTML = '<div class="nada">' + _("Sin coincidencias en los catálogos locales. Pulsa Intro para intentarlo por nombre.") + '</div>';
                } else {
                    d.resultados.forEach(function (r) {
                        var div = document.createElement("div");
                        div.innerHTML = esc(r.nombre) + "<small>" + esc(r.detalle) + "</small>";
                        div.onclick = function () {
                            var extra = { tipo: r.tipo };
                            if (r.ra !== undefined && r.ra !== null) { extra.ra = r.ra; extra.dec = r.dec; }
                            Plan.anadirNombre(r.nombre, extra);
                        };
                        caja.appendChild(div);
                    });
                }
                caja.hidden = false;
            }).catch(function () { caja.hidden = true; });
        }, 250);
    }
    $("plan-buscar").addEventListener("input", sugerir);
    $("plan-buscar").addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            var q = $("plan-buscar").value.trim();
            if (q) Plan.anadirNombre(q);
        } else if (ev.key === "Escape") $("plan-sugerencias").hidden = true;
    });
    document.addEventListener("click", function (ev) {
        if (!ev.target.closest("#plan-sugerencias") && ev.target.id !== "plan-buscar") $("plan-sugerencias").hidden = true;
    });

    Plan.messier = function () {
        error("");
        post("/plan/messier").then(function (d) {
            if (!d.ok) { error(d.error); return; }
            error("");
            $("plan-error").textContent = _("✅ Messier: {n} añadidos", { n: d.anadidos }) + (d.duplicados ? ", " + _("{n} ya estaban", { n: d.duplicados }) : "");
            Plan.cargar();
        });
    };
    Plan.importar = function (input) {
        var f = input.files && input.files[0];
        if (!f) return;
        var lector = new FileReader();
        lector.onload = function () {
            var texto = String(lector.result || "");
            var cuerpo;
            // Lista exportada de Telescopius: CSV con «Right Ascension» (o «Ascensión recta») en la cabecera
            var cabecera = texto.replace(/^\ufeff/, "").split(/\r\n|\n|\r/)[0].toLowerCase();
            if (/right ascension|ascensión recta/.test(cabecera) && /declination|declinación/.test(cabecera)) cuerpo = { telescopius_csv: texto };
            else {
                try { var j = JSON.parse(texto); cuerpo = (j && typeof j === "object" && j.objetos) ? { plan: j } : { nombres: texto }; }
                catch (e) { cuerpo = { nombres: texto }; }
            }
            post("/plan/importar", cuerpo).then(function (d) {
                if (!d.ok) { error(d.error); return; }
                $("plan-error").textContent = textoImportados(d);
                Plan.cargar();
            });
            input.value = "";
        };
        lector.readAsText(f);
    };
    function textoImportados(d) {
        var t = _("✅ Importados {n}", { n: d.anadidos }) + (d.duplicados ? " · " + _("{n} ya estaban", { n: d.duplicados }) : "");
        if (d.con_giro) t += " · " + _("{n} con su giro de encuadre", { n: d.con_giro });
        if (d.moviles) t += " · " + ngettext("{n} que se mueve: su posición se calcula al apuntar", "{n} que se mueven: su posición se calcula al apuntar", d.moviles);
        if (d.omitidos && d.omitidos.length) t += " · ⚠️ " + _("no añadidos: {lista}", { lista: d.omitidos.map(function (o) { return o.nombre + " (" + o.motivo + ")"; }).join(", ") });
        if (d.no_encontrados && d.no_encontrados.length) t += " · " + _("no encontrados: {lista}", { lista: d.no_encontrados.join(", ") });
        return t;
    }

    // ——— Telescopius: listas por la API (telescopius.py) ———
    function pintarTelescopius(d) {
        var lista = $("tl-listas");
        lista.innerHTML = "";
        $("tl-clave-caja").hidden = !!d.clave;
        $("tl-cambiar-clave").hidden = !d.clave;
        if (!d.ok) { $("tl-estado").textContent = "⚠️ " + (d.error || _("No se pudo leer Telescopius")); return; }
        if (!d.clave) { $("tl-estado").textContent = ""; return; }
        $("tl-estado").textContent = d.listas.length ? "" : _("No tienes listas en Telescopius todavía");
        d.listas.forEach(function (l) {
            var li = document.createElement("li");
            li.className = "plan-fila";
            li.innerHTML = '<div class="plan-texto"><div class="plan-nombre">' + esc(l.nombre) + "</div>" +
                (l.n !== null && l.n !== undefined ? '<div class="plan-detalle">' + esc(ngettext("{n} objeto", "{n} objetos", l.n)) + "</div>" : "") + "</div>";
            var b = document.createElement("button");
            b.type = "button";
            b.className = "btn btn-sm btn-primary";
            b.textContent = _("Traer al plan");
            b.onclick = function (ev) {
                ev.stopPropagation();
                b.disabled = true;
                $("tl-estado").textContent = _("Trayendo {lista}…", { lista: l.nombre });
                post("/plan/telescopius/importar", { lista: l.id }).then(function (r) {
                    b.disabled = false;
                    if (!r.ok) { $("tl-estado").textContent = "⚠️ " + r.error; return; }
                    $("tl-estado").textContent = textoImportados(r);
                    $("plan-error").textContent = textoImportados(r);
                    Plan.cargar();
                }).catch(function (e) { b.disabled = false; $("tl-estado").textContent = "⚠️ " + e; });
            };
            li.appendChild(b);
            lista.appendChild(li);
        });
    }
    Plan.abrirTelescopius = function () {
        $("modal-telescopius").classList.add("abierto");
        $("tl-listas").innerHTML = "";
        $("tl-estado").textContent = _("Leyendo tus listas de Telescopius…");
        fetch("/plan/telescopius").then(function (r) { return r.json(); }).then(pintarTelescopius)
            .catch(function (e) { $("tl-estado").textContent = "⚠️ " + e; });
    };
    Plan.cerrarTelescopius = function () { $("modal-telescopius").classList.remove("abierto"); };
    Plan.guardarClaveTelescopius = function () {
        var clave = $("tl-clave").value.trim();
        if (!clave) return;
        $("tl-estado").textContent = _("Comprobando la clave…");
        post("/plan/telescopius/clave", { clave: clave }).then(function (d) { $("tl-clave").value = ""; pintarTelescopius(d); });
    };
    Plan.cambiarClaveTelescopius = function () {
        $("tl-clave-caja").hidden = false;
        $("tl-listas").innerHTML = "";
        $("tl-clave").focus();
    };

    Plan.vaciar = function () {
        if (!datos || !datos.objetos.length) return;
        if (!confirm(_("¿Vaciar el plan? Se borran los {n} objetos y sus resultados. Exporta antes si quieres conservarlo.", { n: datos.objetos.length }))) return;
        post("/plan/vaciar").then(function (d) { if (!d.ok) error(d.error); else Plan.cargar(); });
    };
    Plan.reiniciarResultados = function () {
        if (!confirm(_("¿Poner todos los objetos como pendientes? Los hechos volverán a fotografiarse."))) return;
        post("/plan/reiniciar-resultados").then(function (d) { if (!d.ok) error(d.error); else Plan.cargar(); });
    };

    // ——— Modal de un objeto ———
    function abrirObjeto(id) {
        modalId = id;
        rellenarModal();
        $("modal-plan-objeto").classList.add("abierto");
    }
    function rellenarModal() {
        var o = porId(modalId);
        if (!o) { cerrarObjeto(); return; }
        $("po-nombre").textContent = o.nombre;
        $("po-icono").textContent = icono(o.tipo);
        var v = o.vis || {};
        var datosTxt = [o.tipo ? _(o.tipo) : "", "RA " + o.ra_h.toFixed(3) + " h · Dec " + o.dec_deg.toFixed(2) + "°"];
        if (o.mosaico) datosTxt.push(textoMosaico(o));
        $("po-fotos-titulo").textContent = o.mosaico ? _("Fotos por tesela") : _("Fotos apiladas");
        $("po-quitar-mosaico").hidden = !o.mosaico || o.estado === "en_curso";
        if (v.alt_ahora !== undefined) datosTxt.push(_("ahora a {alt}° · máximo {max}° a las {hora}", { alt: v.alt_ahora, max: v.alt_max, hora: v.hora_max }));
        if (o.prioritario) datosTxt.push(_("⭐ prioritario"));
        $("po-datos").textContent = datosTxt.filter(Boolean).join(" · ");
        var prev = "";
        if (o.estado === "hecho") prev = o.resultado ? _("✅ Hecho el {fecha}", { fecha: o.resultado.fecha }) + (o.resultado.archivo ? " · " + o.resultado.archivo : "") : _("✅ Hecho");
        else if (o.estado === "en_curso") prev = _("▶ En curso");
        else if (o.previsto && o.previsto.programado) prev = _("🗓️ Esta noche de {inicio} a {fin}", { inicio: o.previsto.inicio, fin: o.previsto.fin }) + " · " + fotos(o.previsto.fotos);
        else if (o.previsto) prev = _("⏳ Otra noche: {motivo}", { motivo: o.previsto.motivo });
        else if (o.motivo) prev = "⏳ " + o.motivo;
        if (o.resultado && o.resultado.parcial && o.estado !== "hecho") prev += " · " + ngettext("hay un guardado parcial de {n} foto", "hay un guardado parcial de {n} fotos", o.resultado.fotos);
        $("po-previsto").textContent = prev;
        $("po-nombre-campo").value = o.nombre;
        $("po-fotos").value = o.fotos;
        var botones = $("po-zoom").querySelectorAll("button");
        for (var i = 0; i < botones.length; i++) botones[i].classList.toggle("activo", parseInt(botones[i].dataset.zoom) === o.zoom);
        $("po-exposicion").value = o.exposicion || "";
        $("po-prioritario").checked = !!o.prioritario;
        $("po-giro").value = o.giro !== null && o.giro !== undefined ? Math.round(o.giro) : "";
        $("po-ver-encuadre").href = "/planetario?" + ["ra=" + o.ra_h, "dec=" + o.dec_deg, "nombre=" + encodeURIComponent(o.nombre)]
            .concat(o.giro !== null && o.giro !== undefined ? ["giro=" + o.giro] : []).join("&");
        $("po-exposicion").placeholder = datos ? _("la de config ({s} s)", { s: datos.exposicion_config }) : _("la de config");
        $("po-btn-pendiente").hidden = !(o.estado === "hecho" || (o.resultado && o.resultado.parcial));
        $("po-btn-hecho").hidden = o.estado === "hecho" || o.estado === "en_curso";
        $("po-nota").textContent = o.estado === "en_curso" ? _("El número de fotos y el zoom se aplican al momento; la exposición, al siguiente objeto.") : "";
    }
    function cerrarObjeto() { $("modal-plan-objeto").classList.remove("abierto"); modalId = null; }
    Plan.cerrarObjeto = cerrarObjeto;
    Plan.zoomObjeto = function (btn) {
        var botones = $("po-zoom").querySelectorAll("button");
        for (var i = 0; i < botones.length; i++) botones[i].classList.toggle("activo", botones[i] === btn);
    };
    Plan.fotosObjeto = function (delta) {
        var c = $("po-fotos");
        c.value = Math.min(999, Math.max(1, (parseInt(c.value) || 20) + delta));
    };
    Plan.guardarObjeto = function () {
        if (!modalId) return;
        var activo = $("po-zoom").querySelector("button.activo");
        var exp = parseFloat($("po-exposicion").value);
        var cuerpo = { fotos: parseInt($("po-fotos").value) || 20, zoom: activo ? parseInt(activo.dataset.zoom) : 0, exposicion: exp > 0 ? exp : null,
                       prioritario: $("po-prioritario").checked, giro: $("po-giro").value === "" ? null : parseFloat($("po-giro").value) };
        var nombre = $("po-nombre-campo").value.trim();
        var o = porId(modalId);
        if (nombre && (!o || nombre !== o.nombre)) cuerpo.nombre = nombre;
        post("/plan/objetos/" + modalId, cuerpo).then(function (d) { if (!d.ok) error(d.error); else { cerrarObjeto(); Plan.cargar(); } });
    };
    Plan.quitarMosaico = function () {
        if (!modalId || !confirm(_("¿Hacerlo como un objeto normal, sin mosaico? Se quedará con el centro del mosaico."))) return;
        post("/plan/objetos/" + modalId, { mosaico: null }).then(function (d) { if (!d.ok) error(d.error); else Plan.cargar(); });
    };
    Plan.estadoObjeto = function (estadoNuevo) {
        if (!modalId) return;
        post("/plan/objetos/" + modalId + "/estado", { estado: estadoNuevo }).then(function (d) { if (!d.ok) error(d.error); else { cerrarObjeto(); Plan.cargar(); } });
    };
    Plan.borrarObjeto = function () {
        var o = porId(modalId);
        if (!o || !confirm(_("¿Quitar {nombre} del plan?", { nombre: o.nombre }))) return;
        post("/plan/objetos/" + modalId + "/borrar").then(function (d) { if (!d.ok) error(d.error); else { cerrarObjeto(); Plan.cargar(); } });
    };

    // ——— Cronograma de la noche ———
    Plan.verNoche = function () {
        $("modal-noche").classList.add("abierto");
        pintarNoche();
        clearInterval(timerNoche);
        timerNoche = setInterval(function () { Plan.cargar(); }, 60000);
        Plan.cargar();
    };
    Plan.cerrarNoche = function () { $("modal-noche").classList.remove("abierto"); clearInterval(timerNoche); timerNoche = null; };
    function pintarNoche() {
        var cont = $("crono");
        if (!datos) { cont.innerHTML = '<div class="texto-3">' + _("Cargando...") + '</div>'; return; }
        var d0 = datos.noche_desde_ms, d1 = datos.noche_hasta_ms, ahora = datos.ahora_ms;
        if (!d0 || !d1 || d1 <= d0) { cont.innerHTML = '<div class="texto-3">' + _("Sin ventana nocturna.") + '</div>'; return; }
        var pct = function (ms) { return Math.max(0, Math.min(100, 100 * (ms - d0) / (d1 - d0))); };
        var html = "";
        // Eje de horas
        html += '<div class="crono-eje">';
        var h = new Date(d0); h.setMinutes(0, 0, 0); h = h.getTime() + 3600000;
        for (; h < d1; h += 3600000) html += '<span style="left:' + pct(h).toFixed(2) + '%">' + _("{h}h", { h: new Date(h).getHours() }) + "</span>";
        html += "</div>";
        // Carril del plan: tramos y esperas
        var prog = datos.programa;
        html += '<div class="crono-fila crono-plan"><div class="crono-etq">' + _("Plan") + '</div><div class="crono-pista">';
        prog.esperas.forEach(function (e) {
            html += '<div class="crono-espera" style="left:' + pct(e.inicio_ms).toFixed(2) + '%;width:' + (pct(e.fin_ms) - pct(e.inicio_ms)).toFixed(2) + '%" title="' + esc(_("espera {desde}–{hasta}", { desde: e.inicio, hasta: e.fin })) + '"></div>';
        });
        prog.tramos.forEach(function (t) {
            var o = porId(t.id);
            html += '<div class="crono-tramo" style="left:' + pct(t.inicio_ms).toFixed(2) + '%;width:' + Math.max(0.4, pct(t.fin_ms) - pct(t.inicio_ms)).toFixed(2) + '%" title="' + esc(o ? o.nombre : "") + " " + esc(t.inicio) + "–" + esc(t.fin) + '"></div>';
        });
        if (ahora >= d0 && ahora <= d1) html += '<div class="crono-ahora" style="left:' + pct(ahora).toFixed(2) + '%"></div>';
        html += "</div></div>";
        // Una fila por objeto: programados en su orden, luego el resto que sube esta noche, luego hechos
        var orden = {};
        prog.tramos.forEach(function (t, i) { orden[t.id] = i; });
        var filas = datos.objetos.slice().sort(function (a, b) {
            var ka = a.estado === "en_curso" ? -1 : (orden[a.id] !== undefined ? orden[a.id] : (a.estado === "hecho" ? 2000 : 1000));
            var kb = b.estado === "en_curso" ? -1 : (orden[b.id] !== undefined ? orden[b.id] : (b.estado === "hecho" ? 2000 : 1000));
            return ka - kb;
        });
        var tramoDe = {};
        prog.tramos.forEach(function (t) { tramoDe[t.id] = t; });
        filas.forEach(function (o) {
            var v = o.vis || {};
            if (!v.sube && o.estado !== "hecho" && o.estado !== "en_curso") return;   // no sube esta noche: no ocupa fila
            var t = tramoDe[o.id];
            html += '<div class="crono-fila"><div class="crono-etq" title="' + esc(o.nombre) + (o.prioritario ? " " + esc(_("(prioritario)")) : "") + '">' + (o.prioritario ? "⭐" : icono(o.tipo)) + " " + esc(o.nombre) + '</div><div class="crono-pista">';
            if (v.sube && v.desde_ms && v.hasta_ms) html += '<div class="crono-vis" style="left:' + pct(v.desde_ms).toFixed(2) + '%;width:' + (pct(v.hasta_ms) - pct(v.desde_ms)).toFixed(2) + '%" title="' + esc(_("visible {desde}–{hasta}", { desde: v.desde, hasta: v.hasta })) + '"></div>';
            if (t) html += '<div class="crono-tramo' + (o.estado === "hecho" ? " hecho" : "") + '" style="left:' + pct(t.inicio_ms).toFixed(2) + '%;width:' + Math.max(0.4, pct(t.fin_ms) - pct(t.inicio_ms)).toFixed(2) + '%" title="' + esc(t.inicio) + "–" + esc(t.fin) + " · " + esc(fotos(t.fotos)) + '"></div>';
            if (o.estado === "en_curso" && ahora >= d0) html += '<div class="crono-tramo en-curso" style="left:' + pct(ahora).toFixed(2) + '%;width:1.5%"></div>';
            if (ahora >= d0 && ahora <= d1) html += '<div class="crono-ahora" style="left:' + pct(ahora).toFixed(2) + '%"></div>';
            html += "</div></div>";
        });
        var pie = ngettext("{n} objeto programado", "{n} objetos programados", prog.tramos.length);
        if (prog.fin_previsto) pie += " · " + _("termina hacia las {hora}", { hora: prog.fin_previsto });
        var otra = datos.objetos.filter(function (o) { return o.estado !== "hecho" && o.estado !== "en_curso" && !(o.previsto && o.previsto.programado); }).length;
        if (otra) pie += " · " + ngettext("{n} queda para otra noche", "{n} quedan para otra noche", otra);
        pie += " · " + _("noche de {desde} a {hasta}", { desde: datos.noche_desde, hasta: datos.noche_hasta });
        html += '<div class="crono-pie">' + esc(pie) + "</div>";
        cont.innerHTML = html;
    }

    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { cerrarObjeto(); Plan.cerrarNoche(); } });
    Plan.cargar();
})();
