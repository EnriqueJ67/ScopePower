// static/js/altura_noche.js — gráfico de la altura de un objeto a lo largo de la noche
// (como el del Seestar), para la ficha del planetario.
//
//   import { graficoAltura } from ".../altura_noche.js";
//   graficoAltura(contenedor, { raDeg, decDeg, cuerpo }, observador, ahoraMs, alturaMinima);
//
// Va de las 12:00 a las 12:00 del día siguiente (hora del móvil) que contienen la noche de
// hoy. El fondo tiene el día, los tres crepúsculos y la noche cerrada según la altura del Sol;
// encima van la curva del objeto, la altura mínima de config.ini (línea discontinua), la
// marca de «ahora» y el punto más alto de noche. `cuerpo` (Moon, Jupiter…) hace que la Luna y
// los planetas se calculen moviéndose; para lo demás bastan RA/Dec J2000.
// Todo con Astronomy Engine (el mismo que usa el motor del planetario), sin pedir nada al PC.

import * as Astronomy from "../atlas/vendor/astronomy-engine-2.1.19.esm.js";

const PASO_MIN = 10;
const SVG = "http://www.w3.org/2000/svg";
const ANCHO = 320, ALTO = 118, IZQ = 4, DER = 26, ARRIBA = 18, ABAJO = 16;
// Fondo según la altura del Sol: día, crepúsculo civil, náutico, astronómico y noche
const FRANJAS = [[0, "rgba(120, 170, 255, 0.16)"], [-6, "rgba(230, 150, 60, 0.30)"], [-12, "rgba(70, 90, 190, 0.32)"],
                 [-18, "rgba(40, 50, 120, 0.30)"], [-90, "rgba(0, 0, 0, 0)"]];

function el(nombre, attrs, padre) {
    const e = document.createElementNS(SVG, nombre);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (padre) padre.appendChild(e);
    return e;
}
const hhmm = d => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;

// Altura (grados, con refracción) del objeto y del Sol en el instante `ms`
function alturas(objeto, obs, ms) {
    const fecha = new Date(ms);
    let ra, dec;
    if (objeto.cuerpo && Astronomy.Body[objeto.cuerpo]) {
        const eq = Astronomy.Equator(objeto.cuerpo, fecha, obs, true, true);
        ra = eq.ra; dec = eq.dec;
    } else { ra = objeto.raDeg / 15; dec = objeto.decDeg; }
    const sol = Astronomy.Equator(Astronomy.Body.Sun, fecha, obs, true, true);
    return { alt: Astronomy.Horizon(fecha, obs, ra, dec, "normal").altitude,
             sol: Astronomy.Horizon(fecha, obs, sol.ra, sol.dec, "normal").altitude };
}

export function calcularNoche(objeto, observador, ahoraMs) {
    const obs = new Astronomy.Observer(observador.latitudeDeg, observador.longitudeDeg, observador.elevationM || 0);
    const inicio = new Date(ahoraMs);
    if (inicio.getHours() < 12) inicio.setDate(inicio.getDate() - 1);
    inicio.setHours(12, 0, 0, 0);
    const puntos = [];
    for (let m = 0; m <= 24 * 60; m += PASO_MIN) {
        const ms = inicio.getTime() + m * 60000;
        puntos.push({ ms, ...alturas(objeto, obs, ms) });
    }
    // Lo más alto mientras el Sol está bajo −12° (de noche); si nunca, lo más alto del todo
    const noche = puntos.filter(p => p.sol < -12);
    const maximo = (noche.length ? noche : puntos).reduce((a, p) => (p.alt > a.alt ? p : a));
    return { inicioMs: inicio.getTime(), puntos, maximo, deNoche: noche.length > 0, ahora: { ms: ahoraMs, ...alturas(objeto, obs, ahoraMs) } };
}

export function graficoAltura(contenedor, objeto, observador, ahoraMs, alturaMinima = 0) {
    contenedor.innerHTML = "";
    let d;
    try { d = calcularNoche(objeto, observador, ahoraMs); } catch (e) { console.warn("altura", e); return null; }
    const w = ANCHO - IZQ - DER, h = ALTO - ARRIBA - ABAJO;
    const x = ms => IZQ + (ms - d.inicioMs) / (24 * 3600000) * w;
    const y = alt => ARRIBA + (1 - Math.max(0, Math.min(90, alt)) / 90) * h;
    const svg = el("svg", { viewBox: `0 0 ${ANCHO} ${ALTO}`, class: "grafico-altura", role: "img",
                            "aria-label": _("Altura del objeto a lo largo de la noche") }, contenedor);
    // Franjas del Sol: un rectángulo por tramo seguido del mismo color (sin costuras)
    let desde = 0;
    const colorEn = i => FRANJAS.find(([limite]) => (d.puntos[i].sol + d.puntos[i + 1].sol) / 2 >= limite)[1];
    for (let i = 1; i <= d.puntos.length - 1; i++) {
        if (i < d.puntos.length - 1 && colorEn(i) === colorEn(desde)) continue;
        el("rect", { x: x(d.puntos[desde].ms).toFixed(1), y: ARRIBA, width: (x(d.puntos[i].ms) - x(d.puntos[desde].ms)).toFixed(1), height: h, fill: colorEn(desde) }, svg);
        desde = i;
    }
    // Rejilla, ejes y altura mínima
    for (const alt of [30, 60, 90]) {
        el("line", { x1: IZQ, x2: IZQ + w, y1: y(alt), y2: y(alt), class: "ga-rejilla" }, svg);
        el("text", { x: IZQ + w + 4, y: y(alt) + 3.5, class: "ga-eje" }, svg).textContent = `${alt}°`;
    }
    el("line", { x1: IZQ, x2: IZQ + w, y1: y(0), y2: y(0), class: "ga-horizonte" }, svg);
    if (alturaMinima > 0) el("line", { x1: IZQ, x2: IZQ + w, y1: y(alturaMinima), y2: y(alturaMinima), class: "ga-minima" }, svg);
    for (let hora = 0; hora <= 24; hora += 4) {
        const ms = d.inicioMs + hora * 3600000;
        el("text", { x: Math.min(IZQ + w - 8, Math.max(IZQ + 8, x(ms))), y: ALTO - 3, class: "ga-eje", "text-anchor": "middle" }, svg)
            .textContent = `${String(new Date(ms).getHours()).padStart(2, "0")}h`;
    }
    // Curva: por encima del horizonte, gruesa; por debajo, pegada al cero y tenue
    const tramo = (cond, clase) => {
        let dd = "", dentro = false;
        for (const p of d.puntos) {
            if (cond(p)) { dd += `${dentro ? "L" : "M"}${x(p.ms).toFixed(1)},${y(p.alt).toFixed(1)} `; dentro = true; }
            else dentro = false;
        }
        if (dd) el("path", { d: dd, class: clase }, svg);
    };
    tramo(p => p.alt >= alturaMinima, "ga-curva");
    tramo(p => p.alt < alturaMinima, "ga-curva baja");
    // Máximo de la noche y ahora
    const m = d.maximo;
    el("circle", { cx: x(m.ms), cy: y(m.alt), r: 3, class: "ga-max" }, svg);
    if (d.ahora.ms >= d.inicioMs && d.ahora.ms <= d.inicioMs + 24 * 3600000) {
        el("line", { x1: x(d.ahora.ms), x2: x(d.ahora.ms), y1: ARRIBA, y2: ARRIBA + h, class: "ga-ahora" }, svg);
        el("circle", { cx: x(d.ahora.ms), cy: y(d.ahora.alt), r: 3.5, class: "ga-punto-ahora" }, svg);
    }
    el("text", { x: IZQ, y: 12, class: "ga-titulo" }, svg).textContent =
        _("Ahora {alt}°", { alt: Math.round(d.ahora.alt) }) + " · " +
        (d.deNoche ? _("de noche, máximo {max}° a las {hora}", { max: Math.round(m.alt), hora: hhmm(new Date(m.ms)) })
                   : _("máximo {max}° a las {hora}", { max: Math.round(m.alt), hora: hhmm(new Date(m.ms)) }));
    return d;
}
