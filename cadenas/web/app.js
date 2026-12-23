"use strict";
{
const app = document.getElementById("app");
const ESTADOS = {PENDING: "pendiente", IN_PROGRESS: "en marcha", COMPLETED: "listo", FAILED: "ha fallado", SKIPPED: "no hace falta", IN_QUEUE: "en cola"};
let catalogo;
const borradores = {}; // entrada de cada cadena, para no perderla al cambiar de pestaña
const marcha = {};     // última petición de cada cadena
const heredado = {};   // textos (título, post…) que se conservan al continuar desde un resultado

// Crea elementos siempre con texto, nunca con HTML: los datos vienen de fuera.
function el(tag, attrs = {}, ...hijos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...hijos.flat().filter(h => h != null && h !== false));
  return e;
}

async function pedir(url, opciones = {}) {
  if (opciones.json) {
    opciones = {method: "POST", body: JSON.stringify(opciones.json), headers: {"Content-Type": "application/json"}};
  }
  let r;
  try { r = await fetch(url, opciones); }
  catch { throw new Error("No hay conexión con el servidor. ¿Sigue abierto en la terminal?"); }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = datos.detail;
    const texto = Array.isArray(d)
      ? d.map(x => [x.loc.slice(1).join("."), x.msg.replace("Value error, ", "")].filter(Boolean).join(": ")).join("\n")
      : d || `Error ${r.status}`;
    throw Object.assign(new Error(texto), {datos});
  }
  return datos;
}

const usd = n => n == null ? "según lo que dure el audio" : n < 0.01 ? "menos de 0,01 USD" : `unos ${n.toFixed(2).replace(".", ",")} USD`;
const esEnlace = u => /^https?:\/\//.test(u || "");

function linea(c, pasos) {
  return el("ol", {className: "linea"}, c.pasos.map(p => {
    const s = pasos?.find(x => x.id === p.id);
    return el("li", {className: s?.status || ""}, el("b", {}, p.nombre), el("small", {}, p.modelo_nombre),
      s && el("small", {}, ESTADOS[s.status] + (s.seconds != null ? ` · ${s.seconds} s` : "")));
  }));
}

// ---------- Playground ----------

const ruta = (o, r) => r.split(".").reduce((v, k) => v?.[k], o);

function campo(c, f, valores, cambia, limpiar) {
  const id = "campo-" + f.nombre;
  const poner = v => {
    if (v === "" || v == null) delete valores[f.nombre]; else valores[f.nombre] = v;
    // Un guion o una voz de antes ya no valen: sin esto se pagaría un vídeo con el texto antiguo.
    for (const otro of f.invalida) if (otro in valores) { delete valores[otro]; limpiar[otro]?.(); delete heredado[c.id]; }
    cambia();
  };
  const actual = valores[f.nombre];
  const cuerpo = [];
  if (f.ui === "imagen" || f.ui === "audio") {
    const url = el("input", {id, type: "url", value: actual || "", placeholder: "https://…"});
    const vista = el("div"), aviso = el("small", {role: "status"});
    const pintar = () => {
      const u = valores[f.nombre];
      vista.replaceChildren(...(!esEnlace(u) ? [] : [f.ui === "imagen" ? el("img", {src: u, alt: "Foto elegida"}) : el("audio", {src: u, controls: true})]));
    };
    url.addEventListener("change", () => { poner(url.value.trim()); pintar(); });
    const archivo = el("input", {type: "file", accept: f.ui === "imagen" ? "image/*" : "audio/*", "aria-label": `Subir archivo para ${f.nombre}`});
    archivo.addEventListener("change", async () => {
      const a = archivo.files[0];
      if (!a) return;
      aviso.className = ""; aviso.textContent = "Subiendo…";
      try {
        const r = await pedir("/api/archivos?nombre=" + encodeURIComponent(a.name), {method: "POST", body: a, headers: {"Content-Type": a.type}});
        url.value = r.url; poner(r.url); pintar();
        aviso.textContent = catalogo.simulado ? "Subido. Solo está en la memoria de tu equipo." : "Subido a fal.ai. El enlace caduca en 1 hora.";
      } catch (e) { aviso.className = "error"; aviso.textContent = e.message; }
    });
    pintar();
    limpiar[f.nombre] = () => { url.value = archivo.value = ""; aviso.className = ""; aviso.textContent = "Descartado, porque has cambiado los datos de los que salía."; pintar(); };
    cuerpo.push(archivo, url, aviso, vista);
  } else if (f.opciones) {
    cuerpo.push(el("select", {id, onchange: e => poner(e.target.value)},
      f.opciones.map(o => el("option", {value: o, selected: o === (actual ?? f.defecto)}, o))));
  } else if (f.ui === "texto") {
    const area = el("textarea", {id, maxLength: f.maximo ?? 5000, value: actual || "", oninput: e => poner(e.target.value)});
    limpiar[f.nombre] = () => { area.value = ""; };
    cuerpo.push(area);
  } else {
    const num = f.tipo === "number" || f.tipo === "integer";
    cuerpo.push(el("input", {id, type: num ? "number" : "text", step: "any", value: actual ?? f.defecto ?? "",
      oninput: e => poner(num && e.target.value ? Number(e.target.value) : e.target.value)}));
  }
  return el("div", {className: "campo"}, el("label", {htmlFor: id}, el("code", {}, f.nombre)), ...cuerpo, el("small", {}, f.descripcion));
}

function playground(c) {
  const valores = borradores[c.id] ??= {...c.ejemplos[0]?.entrada};
  const coste = el("span", {className: "suave", role: "status"}), error = el("p", {className: "error", role: "alert"});
  const cuerpo = el("div", {className: "seccion"}), resultado = el("section", {className: "panel"});
  const boton = el("button", {className: "fuerte", onclick: () => lanzar()}, "Generar");
  let espera, jsonRoto = false, vista = "formulario", turno = 0;

  const estimar = () => {
    clearTimeout(espera);
    const mio = ++turno;
    espera = setTimeout(async () => {
      let texto = "";
      try { texto = "Coste: " + usd((await pedir(`/${c.id}/estimate`, {json: valores})).estimated_cost_usd); }
      catch { /* faltan datos: se explica al generar */ }
      if (mio === turno) coste.textContent = texto;
    }, 300);
  };

  function formulario() {
    const avanzados = c.entrada.filter(f => f.avanzado);
    const limpiar = {}, crear = f => campo(c, f, valores, estimar, limpiar);
    cuerpo.replaceChildren(...c.entrada.filter(f => !f.avanzado).map(crear),
      avanzados.length ? el("details", {open: avanzados.some(f => f.nombre in valores && valores[f.nombre] !== f.defecto)},
        el("summary", {}, "Más opciones"), el("div", {className: "panel"}, avanzados.map(crear))) : "");
  }
  function json() {
    cuerpo.replaceChildren(el("textarea", {className: "json", spellcheck: false, "aria-label": "Entrada en JSON", value: JSON.stringify(valores, null, 2),
      oninput: e => {
        try {
          const v = JSON.parse(e.target.value);
          if (!v || typeof v !== "object" || Array.isArray(v)) throw 0;
          for (const k of Object.keys(valores)) delete valores[k];
          Object.assign(valores, v); jsonRoto = false; error.textContent = ""; estimar();
        } catch { jsonRoto = true; error.textContent = "El JSON no es válido."; }
      }}));
  }
  const vistas = {formulario, json};
  const botones = Object.keys(vistas).map(v => el("button", {onclick: () => ver(v)}, v === "json" ? "JSON" : "Formulario"));
  function ver(v) {
    vista = v; jsonRoto = false; error.textContent = "";
    botones.forEach((b, i) => b.setAttribute("aria-pressed", Object.keys(vistas)[i] === v));
    vistas[v]();
  }

  async function lanzar() {
    if (jsonRoto || boton.disabled) return;
    error.textContent = ""; boton.disabled = true;
    try {
      if (!catalogo.simulado) {
        const {estimated_cost_usd: n} = await pedir(`/${c.id}/estimate`, {json: valores});
        if (!confirm(`Esta generación gasta saldo de fal.ai: ${usd(n)}. ¿Seguimos?`)) { boton.disabled = false; return; }
      }
      const p = await pedir(`/${c.id}`, {json: valores});
      marcha[c.id] = {estado: p, entrada: {...valores}, heredado: heredado[c.id]};
      seguir();
    } catch (e) { error.textContent = e.message; boton.disabled = false; }
  }

  async function seguir() {
    const m = marcha[c.id];
    boton.disabled = true;
    while (m.estado.status !== "COMPLETED") {
      pintar(m);
      await new Promise(r => setTimeout(r, 1000));
      if (!resultado.isConnected) return; // al volver a la pestaña se retoma
      try { m.estado = await pedir(m.estado.status_url + "?logs=true"); m.corte = ""; }
      catch (e) {
        if (e.datos) { m.error = e.message; break; }
        m.corte = e.message; // un corte de red no significa que la generación haya parado
      }
    }
    if (!m.salida && !m.error) {
      try { m.salida = await pedir(m.estado.response_url); }
      catch (e) { m.error = e.message; m.salida = e.datos?.partial; }
    }
    boton.disabled = false; pintar(m);
  }

  function pintar(m) {
    const {estado, salida, error: fallo} = m, activa = estado.status !== "COMPLETED" && !fallo;
    const seguirCon = salida && c.continuaciones.find(k => salida[k.tiene] && !salida[k.falta]);
    const textos = c.salida.filter(f => f.tipo === "string" && !f.nombre.includes("."))
      .map(f => [f.nombre, salida?.[f.nombre] ?? m.heredado?.[f.nombre]]).filter(([, t]) => t);
    resultado.replaceChildren(...[
      el("div", {className: "fila entre"}, el("h2", {}, "Resultado"),
        activa && el("button", {onclick: async e => { e.target.disabled = true; try { await pedir(estado.cancel_url, {method: "PUT"}); } catch { /* ya había terminado */ } }}, "Cancelar")),
      linea(c, estado.steps),
      m.corte && el("p", {className: "error"}, m.corte),
      fallo && el("p", {className: "error", role: "alert"}, fallo),
      salida?.video && el("video", {src: salida.video.url, controls: true, playsInline: true}),
      salida?.audio && el("audio", {src: salida.audio.url, controls: true}),
      textos.map(([n, t]) => el("div", {className: "seccion"}, el("div", {className: "fila entre"}, el("h3", {}, el("code", {}, n)), copiar(t)), el("p", {className: "texto"}, t))),
      salida && Object.keys(salida).length > 0 && el("p", {className: "suave"}, estado.simulated ? "Resultado simulado: no se ha gastado nada."
        : [salida.duration && `${salida.duration.toFixed(1).replace(".", ",")} s de audio`, salida.estimated_cost_usd != null && usd(salida.estimated_cost_usd)].filter(Boolean).join(" · ")),
      el("div", {className: "fila"},
        seguirCon && el("button", {onclick: () => {
          for (const [k, r] of Object.entries(seguirCon.copiar)) {
            const v = ruta({entrada: m.entrada, salida}, r);
            if (v == null) delete valores[k]; else valores[k] = v;
          }
          Object.assign(valores, seguirCon.fijar);
          heredado[c.id] = Object.fromEntries(textos);
          ver(vista); estimar();
          document.getElementById("campo-" + (valores.stop_after === "video" && !valores.image_url ? "image_url" : Object.keys(seguirCon.copiar)[0]))?.focus();
        }}, seguirCon.texto),
        salida?.video && el("a", {className: "boton", href: salida.video.url, target: "_blank", rel: "noreferrer"}, "Abrir el vídeo")),
      el("details", {}, el("summary", {}, "Registro y respuesta"),
        el("pre", {}, (estado.logs || []).map(l => `${l.timestamp.slice(11, 19)}  ${l.message}`).join("\n") + (salida ? "\n\n" + JSON.stringify(salida, null, 2) : ""))),
    ].flat().filter(Boolean));
  }

  resultado.append(el("h2", {}, "Resultado"), linea(c), el("p", {className: "suave"}, "Aquí verás avanzar cada modelo y, al final, el vídeo."));
  const nodo = el("div", {className: "dos"},
    el("section", {className: "panel"}, el("div", {className: "fila entre"}, el("h2", {}, "Entrada"), el("div", {className: "fila"}, botones)),
      cuerpo, error, coste, el("div", {className: "fila"},
        el("button", {onclick: () => { for (const k of Object.keys(valores)) delete valores[k]; delete heredado[c.id]; ver(vista); estimar(); }}, "Vaciar"), boton),
      el("small", {className: "suave"}, "Usa solo tu cara y tu voz, o las de alguien que te haya dado permiso.")),
    resultado);
  ver("formulario"); estimar();
  if (marcha[c.id]) seguir();
  return nodo;
}

// ---------- API ----------

function copiar(texto) {
  const b = el("button", {onclick: async () => {
    try { await navigator.clipboard.writeText(texto); b.textContent = "Copiado"; } catch { b.textContent = "Selecciona el texto y cópialo"; }
    setTimeout(() => b.textContent = "Copiar", 1500);
  }}, "Copiar");
  return b;
}

function bloque(titulo, texto) {
  return el("div", {className: "seccion"}, el("div", {className: "fila entre"}, el("h3", {}, titulo), copiar(texto)), el("pre", {}, texto));
}

function tabla(campos, conDefecto) {
  return el("div", {className: "tabla"}, el("table", {},
    el("thead", {}, el("tr", {}, ["Campo", "Tipo", conDefecto && "Por defecto", "Qué es"].filter(Boolean).map(t => el("th", {}, t)))),
    el("tbody", {}, campos.map(f => el("tr", {},
      el("td", {}, el("code", {}, f.nombre)), el("td", {}, f.opciones ? "enum" : f.tipo),
      conDefecto && el("td", {}, f.defecto == null ? "" : el("code", {}, String(f.defecto))),
      el("td", {}, f.descripcion, f.opciones && el("div", {className: "suave"}, "Valores: " + f.opciones.join(", "))))))));
}

function api(c) {
  const url = `${location.origin}/${c.id}`, entrada = c.ejemplos[0].entrada, cuerpo = JSON.stringify(entrada, null, 2);
  const python = `import time
import httpx

entrada = ${cuerpo}

with httpx.Client() as http:
    r = http.post("${url}", json=entrada)
    r.raise_for_status()
    peticion = r.json()
    while peticion["status"] != "COMPLETED":
        time.sleep(2)
        peticion = http.get(peticion["status_url"]).json()

    r = http.get(peticion["response_url"])
    if r.is_error:
        raise SystemExit(r.json()["detail"])
    print(r.json()["video"]["url"])`;
  const js = `const entrada = ${cuerpo};

let r = await fetch("${url}", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(entrada),
});
let peticion = await r.json();
if (!r.ok) throw new Error(JSON.stringify(peticion.detail));

while (peticion.status !== "COMPLETED") {
  await new Promise((ok) => setTimeout(ok, 2000));
  peticion = await (await fetch(peticion.status_url)).json();
}

r = await fetch(peticion.response_url);
const salida = await r.json();
if (!r.ok) throw new Error(salida.detail);
console.log(salida.video.url);`;
  const curl = `curl -X POST ${url} \\
  -H "Content-Type: application/json" \\
  --data-binary @- <<'JSON'
${cuerpo}
JSON

curl ${url}/requests/REQUEST_ID/status
curl ${url}/requests/REQUEST_ID`;
  const rutas = [["POST", "", "Envía la petición y devuelve su request_id"], ["POST", "/estimate", "Estima el coste sin gastar"],
    ["GET", "/requests/{request_id}/status", "Estado, pasos y, con ?logs=true, el registro"],
    ["GET", "/requests/{request_id}", "Resultado. Si falla, devuelve 422 con detail y lo ya generado en partial"],
    ["PUT", "/requests/{request_id}/cancel", "Cancela. Un modelo ya en marcha puede cobrarse"]];
  return el("div", {className: "seccion", style: "gap:36px"},
    el("section", {className: "seccion"}, el("h2", {}, "Rutas"), el("p", {}, "Funciona como la cola de fal.ai: envías, consultas el estado y recoges el resultado."),
      el("div", {className: "tabla"}, el("table", {}, el("tbody", {}, rutas.map(([m, r, d]) => el("tr", {}, el("td", {}, m), el("td", {}, el("code", {}, `/${c.id}${r}`)), el("td", {}, d))))))),
    el("section", {className: "seccion"}, el("h2", {}, "Entrada"), tabla(c.entrada, true)),
    el("section", {className: "seccion"}, el("h2", {}, "Salida"), tabla(c.salida)),
    el("section", {className: "seccion"}, el("h2", {}, "Código"), bloque("Python", python), bloque("JavaScript", js), bloque("cURL (bash)", curl)),
    el("section", {className: "seccion"}, el("h2", {}, "Por dentro"), linea(c),
      el("ul", {}, c.pasos.map(p => el("li", {}, el("a", {href: `https://fal.ai/models/${p.modelo}`, target: "_blank", rel: "noreferrer"}, p.modelo), `: ${p.precio}`)))));
}

// ---------- Ejemplos y navegación ----------

function ejemplos(c) {
  return el("div", {className: "ejemplos"}, c.ejemplos.map(e => el("article", {className: "panel"},
    e.salida?.video ? el("video", {src: e.salida.video.url, controls: true}) : esEnlace(e.entrada.image_url) && el("img", {src: e.entrada.image_url, alt: "Foto de entrada del ejemplo", loading: "lazy"}),
    el("h2", {}, e.titulo), el("p", {}, e.descripcion), el("p", {className: "suave"}, `«${e.entrada.text ?? e.entrada.story}»`),
    e.falta.length > 0 && el("p", {}, "Tienes que añadir: ", el("code", {}, e.falta.join(", "))),
    !e.salida && el("p", {className: "suave"}, "Todavía sin resultado guardado."),
    el("div", {}, el("a", {className: "boton", href: `#/${c.id}`, onclick: () => { borradores[c.id] = {...e.entrada}; delete heredado[c.id]; }}, "Abrir en el Playground")))));
}

function portada() {
  return [el("div", {className: "cabeza"}, el("h1", {}, "Cadenas de vídeo con IA"),
      el("p", {}, "Cada cadena une varios modelos y se usa como si fuera uno solo: con su playground, su API y sus ejemplos.")),
    el("div", {className: "lista"}, catalogo.cadenas.map(c => el("a", {className: "tarjeta", href: `#/${c.id}`},
      el("div", {className: "cabeza"}, el("h2", {}, c.titulo), el("code", {className: "suave"}, c.id), el("p", {}, c.descripcion)), linea(c), el("p", {className: "suave"}, c.precio))))];
}

function navegar() {
  const [, dueno, nombre, pestana = "playground"] = location.hash.split("/");
  const c = catalogo.cadenas.find(x => x.id === `${dueno}/${nombre}`);
  const vistas = {playground: ["Playground", playground], api: ["API", api], ejemplos: ["Ejemplos", ejemplos]};
  document.title = c ? c.titulo : "Cadenas de vídeo";
  if (!c) return app.replaceChildren(...portada());
  const activa = vistas[pestana] ? pestana : "playground";
  app.replaceChildren(
    el("div", {className: "cabeza"}, el("code", {className: "suave"}, c.id), el("h1", {}, c.titulo), el("p", {}, c.descripcion), el("p", {className: "suave"}, c.precio)),
    el("nav", {className: "pestanas", "aria-label": "Secciones de la cadena"}, Object.entries(vistas).map(([k, [t]]) =>
      el("a", {href: `#/${c.id}/${k}`, "aria-current": k === activa && "page"}, t))),
    vistas[activa][1](c));
}

pedir("/api/cadenas").then(d => {
  catalogo = d;
  const modo = document.getElementById("modo");
  modo.hidden = false;
  modo.textContent = d.simulado ? "Simulación: no gasta" : "Modo real: gasta saldo";
  modo.classList.toggle("real", !d.simulado);
  addEventListener("hashchange", navegar);
  navegar();
}).catch(e => app.replaceChildren(el("p", {className: "error"}, e.message)));
}
