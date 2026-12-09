/*
 * Vive Seguro · Descarga de cartera del portal de agentes Seguros Monterrey (SMNYL) · v9
 *
 * Desde «Consultas › Pólizas» (la lista), con TU sesión abierta, entra a cada póliza
 * («DetallePoliza.aspx», el formulario «Consulta de datos generales») y copia su contenido.
 * Al final descarga el archivo vive_seguro_cartera_smnyl_AAAA-MM-DD.csv (se importa en
 * Vive Seguro › Pólizas › Importar del portal Seguros Monterrey, o en Cobranza › Actualizar desde Seguros Monterrey).
 *
 * v9 · PAGOS: además, por cada póliza abre «Consultas › Recibos», escribe la póliza y da Aceptar
 * (prima al cobro, fecha de vencimiento, fecha límite, fecha de pago, centro de pago y estatus de cada recibo).
 * En vida flexible / universal, si el detalle de la póliza tiene botón de ingresos / periodos, también copia
 * «Detalle Ingresos» (fecha de ingreso, importe, moneda, tipo de cambio, importe UDI) y «Periodos».
 * Eso sale en un segundo archivo: vive_seguro_pagos_smnyl_AAAA-MM-DD.csv. Sube los dos juntos en Vive Seguro.
 *
 * v9.1 · Ruta «Seguros › Póliza › (número) › Recibos/Aportaciones» (recibos, y en flexibles Periodos y Detalle
 * Ingresos con «Mostrar Todo») y «Servicios › Portal › Consulta › Rechazo bancario» (intentos de cobro rechazados).
 * Si esa ruta no está disponible, usa «Consultas › Recibos».
 *
 * Método rápido: selecciona la póliza en segundo plano y lee DetallePoliza.aspx.
 * Si el portal no lo permite, usa una ventana auxiliar que da clic en cada póliza y en «Regresar».
 * No guarda ni envía tu contraseña ni manda datos a otro sitio.
 *
 * Uso: en la lista de pólizas abre la consola (Cmd + Option + J), pega este código y Enter.
 * LIMITE = 3 para probar; 0 para todas.
 */
(async () => {
  const LIMITE = 3;            // 0 = todas
  // Para bajar solo ciertas pólizas, escríbelas aquí entre comillas, separadas por comas. Vacío = todas.
  const SOLO_ESTAS = [];
  const REINTENTOS = 2;        // vueltas extra para las que salgan «sin detalle»
  const SOLO_VIGENTES = false; // true = omite anuladas / canceladas
  const INCLUIR_PAGOS = true;      // recibos de cada póliza (Consultas › Recibos)
  const INCLUIR_INGRESOS = true;   // vida flexible: «Detalle Ingresos» / «Periodos» desde el detalle de la póliza
  // Dirección de «Consultas › Recibos». Vacío = la busca en el menú del portal (o la que guardó el marcador de Vive Seguro).
  let URL_RECIBOS = "";
  // Dirección de «Seguros › Póliza» (donde se escribe el número). Vacío = la busca en el menú del portal.
  let URL_POLIZA = "";
  const INCLUIR_RECHAZOS = true;   // «Servicios › Portal › Consulta › Rechazo bancario»
  // Dirección de «Rechazo bancario». Vacío = la busca en el menú del portal (o la que guardó el marcador).
  let URL_RECHAZO = "";
  const PAUSA_MS = 700;
  const ESPERA_MAX_MS = 45000;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const parser = new DOMParser();
  const POLIZA = /^[A-Z]{2}\d{7,12}$/;
  const LISTA_URL = location.href.split("#")[0];
  const DETALLE_URL = new URL("DetallePoliza.aspx", LISTA_URL).href;
  const charset = (document.characterSet || "utf-8").toLowerCase();

  // ---------- panel ----------
  const panel = document.createElement("div");
  panel.style.cssText =
    "position:fixed;z-index:99999;right:16px;bottom:16px;background:#4b2a7b;color:#fff;" +
    "font:14px Arial;padding:12px 16px;border-radius:10px;box-shadow:0 4px 16px rgba(0,0,0,.3);max-width:360px";
  document.body.appendChild(panel);
  let cancelado = false;
  const say = (html) => {
    panel.innerHTML = "<b>Vive Seguro · descarga de cartera (v9.1)</b><br>" + html +
      '<br><a href="#" id="vs_stop" style="color:#ffd27a">Detener y descargar lo que lleva</a>';
    const stop = document.getElementById("vs_stop");
    if (stop) stop.onclick = (e) => { e.preventDefault(); cancelado = true; };
  };

  const gridOf = (doc) => doc && doc.querySelector("table[id$='GVPolList'], table[id*='GVPolList']");
  const textoDe = (doc) => (doc && doc.body && (doc.body.innerText || doc.body.textContent) || "");
  const esDetalleDe = (doc, numero) => {
    const t = textoDe(doc);
    return /consulta de datos generales/i.test(t) && (!numero || t.includes(numero));
  };

  // ---------- tablas de recibos / ingresos / periodos (mismos encabezados que el marcador de Vive Seguro) ----------
  const COLS_PAGOS = ["fuente", "poliza", "ramo", "recibo", "fecha_vencimiento", "conducto", "subconducto", "tipo_recibo",
    "forma_pago", "moneda", "contratante", "prima_al_cobro", "fecha_limite_pago", "fecha_pago", "centro_pago",
    "estatus", "estatus_cobranza", "fecha_ultimo_intento", "numero_intento", "importe_ultimo_intento",
    "estatus_ultimo_intento", "en_proceso", "fecha_procesamiento",
    "fecha_ingreso", "importe_pagado", "tipo_cambio", "importe_udi", "tipo_pago",
    "anualidad", "desde", "hasta", "prima_basica", "prima_adicional", "pagos_ingresados"];
  const HEAD = {
    "ramo": "ramo", "no poliza": "poliza", "poliza": "poliza", "recibo": "recibo",
    "fecha de vencimiento": "fecha_vencimiento", "conducto de cobro": "conducto",
    "subconducto de cobro": "subconducto", "tipo de recibo": "tipo_recibo", "forma de pago": "forma_pago",
    "moneda": "moneda", "contratante": "contratante", "prima al cobro": "prima_al_cobro",
    "fecha limite de pago": "fecha_limite_pago", "fecha de pago": "fecha_pago", "centro de pago": "centro_pago",
    "estatus": "estatus", "estatus cobranza": "estatus_cobranza", "fecha ultimo intento": "fecha_ultimo_intento",
    "numero de intento": "numero_intento", "importe ultimo intento m n": "importe_ultimo_intento",
    "importe ultimo intento mn": "importe_ultimo_intento", "importe ultimo intento": "importe_ultimo_intento",
    "estatus ultimo intento": "estatus_ultimo_intento", "en proceso": "en_proceso",
    "fecha de procesamiento": "fecha_procesamiento",
    "fecha de ingreso": "fecha_ingreso", "importe pagado": "importe_pagado", "moneda pago": "moneda",
    "tipo cambio del pago": "tipo_cambio", "tipo de cambio": "tipo_cambio", "importe udi": "importe_udi",
    "tipo de pago": "tipo_pago", "anualidad": "anualidad", "desde": "desde", "hasta": "hasta",
    "prima basica": "prima_basica", "prima adicional": "prima_adicional", "pagos ingresados": "pagos_ingresados",
  };
  const FECHA = /\b\d{1,2}\/\d{1,2}\/\d{4}\b/;
  const POLIZA_EN = /\b([A-Z]{2}\d{7,12})\b/;
  const llano = (t) => (t || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z ]/g, " ").replace(/\s+/g, " ").trim();
  const celda = (el) => (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
  // encabezados de «Rechazo bancario» (solo se usan en esa pantalla)
  const HEAD_RECHAZO = {
    "fecha": "fecha_ultimo_intento", "fecha de rechazo": "fecha_ultimo_intento", "fecha rechazo": "fecha_ultimo_intento",
    "fecha de intento": "fecha_ultimo_intento", "fecha del intento": "fecha_ultimo_intento", "fecha de cobro": "fecha_ultimo_intento",
    "fecha de aplicacion": "fecha_ultimo_intento", "intento": "numero_intento", "no intento": "numero_intento",
    "no de intento": "numero_intento", "numero de intento": "numero_intento", "num intento": "numero_intento",
    "numero intento": "numero_intento", "intentos": "numero_intento",
    "motivo": "estatus_ultimo_intento", "motivo de rechazo": "estatus_ultimo_intento", "motivo rechazo": "estatus_ultimo_intento",
    "causa": "estatus_ultimo_intento", "causa de rechazo": "estatus_ultimo_intento", "descripcion": "estatus_ultimo_intento",
    "descripcion del rechazo": "estatus_ultimo_intento", "descripcion rechazo": "estatus_ultimo_intento", "rechazo": "estatus_ultimo_intento",
    "estatus": "estatus_cobranza", "estado": "estatus_cobranza", "importe": "importe_ultimo_intento",
    "importe rechazado": "importe_ultimo_intento", "monto": "importe_ultimo_intento", "prima": "importe_ultimo_intento",
    "recibo": "recibo", "no recibo": "recibo", "numero de recibo": "recibo", "conducto": "conducto",
    "conducto de cobro": "conducto", "fecha de vencimiento": "fecha_vencimiento", "vencimiento": "fecha_vencimiento",
    "moneda": "moneda", "poliza": "poliza", "no poliza": "poliza",
  };
  function leerRechazos(doc, numero) {
    const out = [];
    if (!doc) return out;
    doc.querySelectorAll("table").forEach((table) => {
      let header = null;
      [...table.rows].forEach((tr) => {
        if (tr.closest("table") !== table) return;
        const cells = [...tr.cells];
        if (!header) {
          const cols = cells.map((c) => HEAD_RECHAZO[llano(celda(c))] || null);
          const set = new Set(cols.filter(Boolean));
          if (set.has("fecha_ultimo_intento") && set.size >= 2 && cells.length <= 20) header = cols;
          return;
        }
        const row = { fuente: "cobranza" };
        header.forEach((col, i) => { if (col && cells[i]) row[col] = celda(cells[i]); });
        if (!FECHA.test(row.fecha_ultimo_intento || "")) return;
        const m = (row.poliza || "").toUpperCase().match(POLIZA_EN);
        if (m) { if (numero && m[1] !== numero) return; row.poliza = m[1]; }
        else if (numero) row.poliza = numero;
        else return;
        if (!row.estatus_cobranza) row.estatus_cobranza = "Rechazado";
        out.push(row);
      });
    });
    return out;
  }

  function leerPagos(doc, polizaFija) {
    if (!doc) return [];
    const pm = celda(doc.body || doc.documentElement).match(/n[uú]mero de p[oó]liza\s*:?\s*([A-Z]{2}\d{7,12})/i);
    const polizaPagina = (pm ? pm[1] : polizaFija || "").toUpperCase();
    const out = [];
    doc.querySelectorAll("table").forEach((table) => {
      let header = null, fuente = null;
      [...table.rows].forEach((tr) => {
        if (tr.closest("table") !== table) return;
        const cells = [...tr.cells];
        if (!header) {
          const cols = cells.map((c) => HEAD[llano(celda(c))] || null);
          const set = new Set(cols.filter(Boolean));
          if (set.has("fecha_ingreso")) fuente = "ingresos";
          else if (set.has("anualidad") && (set.has("prima_basica") || set.has("pagos_ingresados"))) fuente = "periodo";
          else if (!set.has("poliza") && !polizaPagina) return;
          else if (["estatus_cobranza", "numero_intento", "estatus_ultimo_intento"].some((c) => set.has(c))) fuente = "cobranza";
          else if (["prima_al_cobro", "fecha_pago", "fecha_limite_pago"].some((c) => set.has(c))) fuente = "recibos";
          if (fuente) header = cols;
          return;
        }
        const row = { fuente };
        header.forEach((col, i) => { if (col && cells[i]) row[col] = celda(cells[i]); });
        const m = (row.poliza || "").toUpperCase().match(POLIZA_EN) || polizaPagina.match(POLIZA_EN);
        if (!m) return;
        row.poliza = m[1];
        if (fuente === "ingresos" && !FECHA.test(row.fecha_ingreso || "")) return;
        if (fuente === "periodo" && !FECHA.test(row.desde || "")) return;
        out.push(row);
      });
    });
    return out;
  }
  const firmaPagos = (doc) => { try { return leerPagos(doc).map((r) => r.poliza + r.recibo + r.fecha_ingreso).join("|"); } catch (e) { return ""; } };

  function filas(doc) {
    const grid = gridOf(doc);
    if (!grid) return [];
    const out = [];
    grid.querySelectorAll("tr").forEach((tr) => {
      const tds = tr.querySelectorAll(":scope > td");
      if (tds.length < 5) return;
      const numero = tds[0].textContent.trim().split(/\s+/)[0];
      const a = tds[0].querySelector("a");
      if (!a || !POLIZA.test(numero)) return;
      const m = (a.getAttribute("href") || "").match(/__doPostBack\('([^']+)','([^']*)'\)/);
      out.push({ numero, a, target: m && m[1], arg: m ? m[2] : "",
        celdas: [...tds].slice(0, 5).map((td) => td.textContent.replace(/\s+/g, " ").trim()) });
    });
    return out;
  }

  function paginas(doc) {
    const out = {};
    const grid = gridOf(doc);
    if (!grid) return out;
    grid.querySelectorAll("a[href*='Page$']").forEach((a) => {
      const m = a.getAttribute("href").match(/__doPostBack\('([^']+)','Page\$(\d+)'\)/);
      if (m) out[parseInt(m[2], 10)] = m[1];
    });
    return out;
  }

  // ---------- lectura del formulario: solo etiquetas y valores ----------
  const ETIQUETAS = ["tipo de seguro", "plan", "estatus", "suma asegurada", "moneda", "fecha emision",
    "forma de pago", "medio de cobro", "banco", "numero de token/cuenta clabe", "dia de cobro", "agente",
    "e-mail", "telefono", "contratante", "asegurados", "fecha de nacimiento", "calle y numero", "colonia",
    "ciudad o municipio", "estado", "codigo postal", "pais", "correo electronico", "telefono particular",
    "telefono oficina"];
  const norm = (t) => (t || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/:/g, " ").replace(/\s+/g, " ").trim();
  function lineas(node) {
    const out = [];
    const w = node.ownerDocument.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const t = w.currentNode.nodeValue.replace(/\s+/g, " ").trim();
      if (t) out.push(t);
    }
    return out;
  }
  function extraer(doc) {
    const celdas = [...doc.querySelectorAll("td, th")];
    const idx = {};
    celdas.forEach((c, i) => {
      const k = norm(lineas(c).join(" "));
      if (ETIQUETAS.includes(k) && !(k in idx)) idx[k] = i;
    });
    const esEtiqueta = new Set(Object.values(idx));
    const campos = [];
    for (const k of ETIQUETAS) {
      if (!(k in idx)) continue;
      const i = idx[k];
      let valor = [];
      for (let j = i + 1; j < Math.min(i + 3, celdas.length); j++) {
        if (esEtiqueta.has(j)) break;
        valor = lineas(celdas[j]);
        if (valor.length) break;
      }
      campos.push({ clave: k, etiqueta: lineas(celdas[i]).join(" "), valor });
    }
    return campos;
  }

  // ---------- peticiones en segundo plano (método rápido) ----------
  const decode = async (resp) => {
    const buf = await resp.arrayBuffer();
    const m = (resp.headers.get("content-type") || "").match(/charset=([\w-]+)/i);
    try { return new TextDecoder((m && m[1]) || charset).decode(buf); }
    catch (e) { return new TextDecoder("utf-8").decode(buf); }
  };
  function cuerpo(fromDoc, target, arg) {
    const form = fromDoc.querySelector("form");
    const body = new URLSearchParams();
    form.querySelectorAll("input, select, textarea").forEach((el) => {
      if (!el.name) return;
      const t = (el.type || "").toLowerCase();
      if (["submit", "button", "image", "file", "reset"].includes(t)) return;
      if ((t === "checkbox" || t === "radio") && !el.checked) return;
      body.append(el.name, el.value);
    });
    body.set("__EVENTTARGET", target);
    body.set("__EVENTARGUMENT", arg || "");
    return { action: new URL(form.getAttribute("action") || LISTA_URL, LISTA_URL).href, body };
  }
  async function postSinSeguir(fromDoc, target, arg) {
    const { action, body } = cuerpo(fromDoc, target, arg);
    // redirect: "manual" → no seguimos el salto a otro dominio (eso era lo que Chrome bloqueaba)
    const r = await fetch(action, { method: "POST", body, credentials: "include", redirect: "manual",
      headers: { "Content-Type": "application/x-www-form-urlencoded" } });
    return r.type === "opaqueredirect" ? null : parser.parseFromString(await decode(r), "text/html");
  }
  async function detalleRapido(listDoc, fila) {
    const directo = await postSinSeguir(listDoc, fila.target, fila.arg);
    if (directo && esDetalleDe(directo, fila.numero)) return directo;
    const r = await fetch(DETALLE_URL, { credentials: "include", redirect: "manual" });
    if (r.type === "opaqueredirect" || !r.ok) return null;
    const d = parser.parseFromString(await decode(r), "text/html");
    return esDetalleDe(d, fila.numero) ? d : null;
  }

  // ---------- ventana auxiliar (método de respaldo) ----------
  let win = null, marca = 0;
  const docDe = () => { try { return win.document; } catch (e) { return null; } };
  const marcar = () => { const d = docDe(); if (d) d.__vs = ++marca; return marca; };
  async function esperar(cond, ms = ESPERA_MAX_MS) {
    const fin = Date.now() + ms;
    while (Date.now() < fin) {
      if (cancelado || !win || win.closed) return null;
      const d = docDe();
      // «interactive» basta: algunas pólizas tienen imágenes o recursos del portal que nunca terminan de cargar,
      // y el formulario ya está completo aunque la página siga «cargando».
      try {
        if (d && d.readyState !== "loading" && cond(d)) {
          if (d.readyState !== "complete") { await sleep(1200); try { win.stop(); } catch (e) { /* */ } }
          if (docDe() === d) return d;
        }
      } catch (e) { /* cargando */ }
      await sleep(300);
    }
    return null;
  }
  const esperarNuevo = (m, cond, ms) => esperar((d) => d.__vs !== m && cond(d), ms);
  function postbackEn(d, target, arg, a) {
    try { win.open = (u) => { win.location.href = u; return win; }; } catch (e) { /* */ }
    if (target && typeof win.__doPostBack === "function") win.__doPostBack(target, arg || "");
    else if (a) a.click();
  }
  async function abrirAux() {
    if (win && !win.closed) return true;
    win = window.open(LISTA_URL, "vs_smnyl_aux", "width=900,height=700");
    if (!win) return false;
    window.focus();
    return !!(await esperar((d) => filas(d).length > 0));
  }
  async function auxIrAPagina(pg, desdeCero) {
    let d = docDe();
    if (desdeCero || !d || !filas(d).length || !d.__vs_pg) {
      const m = marcar(); win.location.href = LISTA_URL;
      d = await esperarNuevo(m, (x) => filas(x).length > 0);
      if (!d) return null;
      d.__vs_pg = 1;
    }
    // avanza por el paginador hasta la página pedida (de ser necesario, en varios saltos «...»)
    for (let saltos = 0; d && d.__vs_pg !== pg && saltos < 30; saltos++) {
      const pags = paginas(d);
      let destino = pags[pg] ? pg : null;
      if (!destino) {
        const cand = Object.keys(pags).map(Number);
        destino = pg > d.__vs_pg ? Math.max(...cand.filter((n) => n < pg && n > d.__vs_pg))
                                 : Math.min(...cand.filter((n) => n > pg && n < d.__vs_pg));
        if (!isFinite(destino)) return d;
      }
      const m = marcar();
      postbackEn(d, pags[destino], "Page$" + destino);
      d = await esperarNuevo(m, (x) => filas(x).length > 0);
      if (d) d.__vs_pg = destino;
    }
    return d;
  }
  async function detalleAux(numero, pg, desdeCero) {
    let d = await auxIrAPagina(pg, desdeCero);
    let fila = d && filas(d).find((r) => r.numero === numero);
    if (!fila) {
      d = await auxIrAPagina(pg, true);
      fila = d && filas(d).find((r) => r.numero === numero);
    }
    if (!fila) return null;
    let m = marcar();
    postbackEn(d, fila.target, fila.arg, fila.a);
    const det = await esperarNuevo(m, (x) => esDetalleDe(x, numero), desdeCero ? ESPERA_MAX_MS * 2 : ESPERA_MAX_MS);
    const html = det ? extraer(det) : null;
    if (det && INCLUIR_INGRESOS) {
      const ing = await ingresosDesdeDetalle(det, numero);
      if (ing) {
        pagos.push(...ing.filas);
        if (ing.salio) {   // se fue a otra pantalla: la lista se vuelve a cargar en la siguiente póliza
          const dd = docDe();
          if (dd) dd.__vs_pg = undefined;
          return html;
        }
      }
    }
    if (det) {
      // «Regresar» del propio portal → vuelve a la lista
      const btn = det.querySelector("[id$='btnRegresar']");
      m = marcar();
      if (btn) btn.click(); else win.history.back();
      d = await esperarNuevo(m, (x) => filas(x).length > 0, 15000);
      if (d) d.__vs_pg = filas(d).some((r) => r.numero === numero) ? pg : undefined; // si no, se recarga
    }
    return html;
  }

  // ---------- vida flexible: «Detalle Ingresos» desde el detalle de la póliza ----------
  const BOTON_INGRESOS = /ingreso|aportaci|periodo|estado de cuenta|fondo/;
  const fallosIngresos = {};
  const clicables = (d) => [...d.querySelectorAll("a, input[type='submit'], input[type='button'], button")];
  const textoBoton = (b) => llano(b.value || b.textContent || b.title || "");
  async function ingresosDesdeDetalle(det, numero) {
    const boton = clicables(det).find((b) => BOTON_INGRESOS.test(textoBoton(b)) && !/regresar|imprimir/.test(textoBoton(b))
      && !b.closest("[id*='enu'], [class*='enu'], nav") && (fallosIngresos[textoBoton(b)] || 0) < 2);
    if (!boton) return null;
    const m = marcar();
    const href = boton.getAttribute && boton.getAttribute("href");
    const pb = href && href.match(/__doPostBack\('([^']+)','([^']*)'\)/);
    if (pb) postbackEn(det, pb[1], pb[2]); else boton.click();
    let d = await esperar((x) => leerPagos(x, numero).some((r) => r.fuente === "ingresos" || r.fuente === "periodo"), 25000);
    if (!d) {
      console.warn("Vive Seguro: no apareció «Detalle Ingresos» de", numero, "tras el botón", textoBoton(boton));
      fallosIngresos[textoBoton(boton)] = (fallosIngresos[textoBoton(boton)] || 0) + 1;
      return { filas: [], salio: docDe() && docDe().__vs !== m };
    }
    // «Mostrar Todo»: todas las anualidades
    const todo = clicables(d).find((b) => /mostrar todo/.test(textoBoton(b)));
    if (todo) {
      const antes = firmaPagos(d);
      todo.click();
      const d2 = await esperar((x) => firmaPagos(x) && firmaPagos(x) !== antes, 12000);
      if (d2) d = d2;
    }
    return { filas: leerPagos(d, numero), salio: true };
  }

  // ---------- «Consultas › Recibos» por póliza ----------
  function urlRecibos() {
    if (URL_RECIBOS) return URL_RECIBOS;
    try { const g = localStorage.getItem("vive_seguro_smnyl_url_recibos"); if (g) return g; } catch (e) { /* */ }
    const enlaces = [...document.querySelectorAll("a[href]")].filter((a) => {
      const t = llano(a.textContent), h = a.getAttribute("href") || "";
      return /^(consulta de )?recibos( y aportaciones)?$/.test(t) && !/^javascript|^#/.test(h);
    });
    return enlaces.length ? new URL(enlaces[0].getAttribute("href"), LISTA_URL).href : "";
  }
  function formRecibos(d) {
    if (!d || !d.querySelector) return null;
    const etiqueta = (r) => llano((r.id && d.querySelector(`label[for='${r.id}']`) && d.querySelector(`label[for='${r.id}']`).textContent)
      || (r.nextSibling && r.nextSibling.textContent) || (r.parentElement && r.parentElement.textContent) || r.value);
    const radio = [...d.querySelectorAll("input[type='radio']")].find((r) => /poliza/.test(etiqueta(r)) || /poliz/i.test((r.value || "") + (r.id || "")));
    const textos = [...d.querySelectorAll("input[type='text'], input:not([type])")].filter((i) => !i.disabled || /poliz/i.test(i.id + i.name));
    const input = textos.find((i) => /poliz/i.test((i.id || "") + (i.name || "")))
      || (() => { const sinFecha = textos.filter((i) => !/fecha|desde|hasta|date|fec/i.test((i.id || "") + (i.name || ""))); return sinFecha.length === 1 ? sinFecha[0] : null; })();
    const boton = clicables(d).find((b) => textoBoton(b) === "aceptar");
    return input && boton ? { radio, input, boton } : null;
  }
  const sinResultados = (d) => /no se encontr|no existe|no hay|sin informacion|sin registros|no cuenta con/.test(llano(textoDe(d)));
  async function recibosDe(numero, url) {
    let d = docDe();
    if (!formRecibos(d)) {
      const m = marcar();
      win.location.href = url;
      d = await esperarNuevo(m, (x) => !!formRecibos(x), 30000);
      if (!d) return null;
    }
    let f = formRecibos(d);
    if (f.radio && !f.radio.checked) {
      const m = marcar();
      f.radio.click();
      await sleep(900);
      d = await esperar((x) => (x.__vs !== m || x === d) && !!formRecibos(x) && !formRecibos(x).input.disabled, 15000);
      if (!d) return null;
      f = formRecibos(d);
    }
    const antes = firmaPagos(d);
    f.input.value = numero;
    f.input.dispatchEvent(new Event("change", { bubbles: true }));
    const m = marcar();
    try { win.open = (u) => { win.location.href = u; return win; }; } catch (e) { /* */ }
    f.boton.click();
    const r = await esperar((x) => {
      if (leerPagos(x, numero).some((p) => p.poliza === numero && p.fuente === "recibos")) return true;
      const cambio = x.__vs !== m || firmaPagos(x) !== antes;
      return cambio && !!formRecibos(x) && (sinResultados(x) || !leerPagos(x).length) && x.readyState === "complete";
    }, 30000);
    if (!r) return null;
    return leerPagos(r, numero).filter((p) => p.poliza === numero && p.fuente === "recibos");
  }

  // ---------- «Seguros › Póliza › (número) › Recibos/Aportaciones / Rechazo bancario» ----------
  function urlPoliza() {
    if (URL_POLIZA) return URL_POLIZA;
    try { const g = localStorage.getItem("vive_seguro_smnyl_url_poliza"); if (g) return g; } catch (e) { /* */ }
    const lista = LISTA_URL.split("?")[0].toLowerCase();
    const enlaces = [...document.querySelectorAll("a[href]")].filter((a) => {
      const t = llano(a.textContent), h = a.getAttribute("href") || "";
      return /^(consulta de )?poliza$/.test(t) && !/^javascript|^#/.test(h) && new URL(h, LISTA_URL).href.split("?")[0].toLowerCase() !== lista;
    });
    // prefiere el que está bajo «Seguros» en el menú
    const bajoSeguros = enlaces.find((a) => { let n = a.parentElement; for (let k = 0; n && k < 6; k++, n = n.parentElement) { if (/^seguros\b/.test(llano(n.textContent))) return true; } return false; });
    const a = bajoSeguros || enlaces[0];
    return a ? new URL(a.getAttribute("href"), LISTA_URL).href : "";
  }
  const enlacePor = (d, re) => d && clicables(d).find((b) => re.test(textoBoton(b)) && !/regresar/.test(textoBoton(b)));
  const RE_REC_APORT = /^recibos?\s*(y\s*)?aportaciones?$|^recibos aportaciones$/;
  const RE_RECHAZO = /rechazo/;
  function formPoliza(d) {
    if (!d || !d.querySelector) return null;
    const textos = [...d.querySelectorAll("input[type='text'], input:not([type])")].filter((i) => !i.disabled && i.offsetParent !== null || /poliz/i.test((i.id || "") + (i.name || "")));
    const input = textos.find((i) => /poliz/i.test((i.id || "") + (i.name || "")))
      || (() => { const sf = textos.filter((i) => !/fecha|desde|hasta|date|fec|busca|search|usuario|user/i.test((i.id || "") + (i.name || ""))); return sf.length === 1 ? sf[0] : null; })();
    const boton = clicables(d).find((b) => /^(aceptar|buscar|consultar|ir|ver|continuar)$/.test(textoBoton(b)));
    return input && boton ? { input, boton } : null;
  }
  function clic(d, b) {
    const href = b.getAttribute && b.getAttribute("href");
    const pb = href && href.match(/__doPostBack\('([^']+)','([^']*)'\)/);
    try { win.open = (u) => { win.location.href = u; return win; }; } catch (e) { /* */ }
    if (pb) postbackEn(d, pb[1], pb[2]); else b.click();
  }
  async function abrirPoliza(numero, url) {
    const m0 = marcar();
    win.location.href = url;
    let d = await esperarNuevo(m0, (x) => !!formPoliza(x) || !!enlacePor(x, RE_REC_APORT), 30000);
    if (!d) return null;
    if (enlacePor(d, RE_REC_APORT) && celda(d.body).includes(numero)) return d;
    const f = formPoliza(d);
    if (!f) return null;
    f.input.value = numero;
    f.input.dispatchEvent(new Event("change", { bubbles: true }));
    const m = marcar();
    clic(d, f.boton);
    d = await esperar((x) => (x.__vs !== m) && (!!enlacePor(x, RE_REC_APORT) || !!enlacePor(x, RE_RECHAZO)
      || clicables(x).some((b) => textoBoton(b).toUpperCase() === llano(numero).toUpperCase() || (b.textContent || "").trim() === numero)), 30000);
    if (!d) return null;
    // a veces sale una lista con la póliza: clic en ella
    if (!enlacePor(d, RE_REC_APORT) && !enlacePor(d, RE_RECHAZO)) {
      const link = clicables(d).find((b) => (b.textContent || "").trim() === numero);
      if (!link) return null;
      const m2 = marcar();
      clic(d, link);
      d = await esperar((x) => x.__vs !== m2 && (!!enlacePor(x, RE_REC_APORT) || !!enlacePor(x, RE_RECHAZO)), 30000);
    }
    return d;
  }
  async function pagosPorPoliza(numero, url) {
    const res = { filas: [], ok: false };
    let d = await abrirPoliza(numero, url);
    if (!d) return res;
    res.ok = true;
    const polizaDoc = d;
    // Recibos/Aportaciones
    const ra = enlacePor(d, RE_REC_APORT);
    if (ra) {
      const m = marcar();
      clic(d, ra);
      let r = await esperar((x) => (x.__vs !== m || firmaPagos(x)) && (leerPagos(x, numero).length > 0
        || (x.__vs !== m && x.readyState === "complete" && sinResultados(x))), 30000);
      if (r) {
        const todo = clicables(r).find((b) => /mostrar todo/.test(textoBoton(b)));
        if (todo) {
          const antes = firmaPagos(r);
          const m2 = marcar();
          clic(r, todo);
          const r2 = await esperar((x) => (x.__vs !== m2 || firmaPagos(x) !== antes) && firmaPagos(x) && firmaPagos(x) !== antes, 15000);
          if (r2) r = r2;
        }
        res.filas.push(...leerPagos(r, numero).filter((p) => p.poliza === numero && p.fuente !== "cobranza"));
      } else console.warn("Vive Seguro: Recibos/Aportaciones de", numero, "no cargó");
    }
    return res;
  }

  // ---------- «Servicios › Portal › Consulta › Rechazo bancario» (todas las pólizas) ----------
  function urlRechazo() {
    if (URL_RECHAZO) return URL_RECHAZO;
    try { const g = localStorage.getItem("vive_seguro_smnyl_url_rechazo"); if (g) return g; } catch (e) { /* */ }
    const a = [...document.querySelectorAll("a[href]")].find((x) => /rechazo/.test(llano(x.textContent)) && !/^javascript|^#/.test(x.getAttribute("href") || ""));
    return a ? new URL(a.getAttribute("href"), LISTA_URL).href : "";
  }
  async function rechazosTodos(url) {
    const m0 = marcar();
    win.location.href = url;
    let d = await esperarNuevo(m0, (x) => x.readyState === "complete" && !!x.body, 30000);
    if (!d) return null;
    let filasR = leerRechazos(d);
    const aceptar = clicables(d).find((b) => /^(aceptar|buscar|consultar)$/.test(textoBoton(b)));
    if (!filasR.length && aceptar) {
      const m = marcar();
      clic(d, aceptar);
      d = await esperar((x) => (x.__vs !== m) && x.readyState === "complete" && (leerRechazos(x).length > 0 || sinResultados(x)), 40000);
      if (!d) return null;
      filasR = leerRechazos(d);
    }
    // más páginas (1, 2, 3… al pie de la tabla)
    for (let pg = 2; pg < 60 && !cancelado; pg++) {
      const link = [...d.querySelectorAll("a[href*='Page$']")].find((a) => new RegExp("'Page\\$" + pg + "'").test(a.getAttribute("href")));
      if (!link) break;
      const m = marcar();
      clic(d, link);
      const d2 = await esperar((x) => x.__vs !== m && x.readyState === "complete" && leerRechazos(x).length > 0, 30000);
      if (!d2) break;
      d = d2;
      filasR.push(...leerRechazos(d));
    }
    return filasR;
  }

  // ---------- recorrido ----------
  const lista = [], detalles = [], errores = [], filaDe = {}, pagos = [], sinPagos = [];
  let porHacerTodas = [];
  const hechasRuta = new Set();
  let metodo = "ventana", fallosRapido = 0; // en el portal real el método rápido responde error 500
  try {
    if (!gridOf(document)) throw new Error("Abre primero Consultas › Pólizas (la lista) y vuelve a pegar el código.");
    // Fase 1: la lista completa (todas las páginas). Se recorre en la ventana auxiliar, como si dieras clic
    // en 1, 2, 3… al pie de la lista (en el portal real las peticiones en segundo plano dan error 500).
    const paginasDoc = { 1: document };
    const indice = [], vistos = new Set();
    let d = document, pagina = 1;
    if (metodo === "ventana") {
      if (!(await abrirAux())) throw new Error("Chrome bloqueó la ventana auxiliar: clic en el ícono de ventana bloqueada › «Permitir siempre» y vuelve a pegar el código.");
      d = docDe();
      d.__vs_pg = 1;
    }
    while (d && !cancelado) {
      let nuevas = 0;
      for (const r of filas(d)) {
        if (vistos.has(r.numero)) continue;
        vistos.add(r.numero);
        nuevas++;
        lista.push(r.celdas);
        filaDe[r.numero] = r.celdas;
        if (SOLO_VIGENTES && /anulad|cancelad/i.test(r.celdas[4] || "")) continue;
        indice.push({ numero: r.numero, pagina });
      }
      say(`Leyendo la lista: página ${pagina} · ${lista.length} pólizas`);
      if (!nuevas && pagina > 1) break;
      const pags = paginas(d);
      const sig = Object.keys(pags).map(Number).filter((n) => n > pagina).sort((a, b) => a - b)[0];
      if (!sig) break;
      if (metodo === "ventana") {
        const m = marcar();
        postbackEn(d, pags[sig], "Page$" + sig);
        d = await esperarNuevo(m, (x) => filas(x).length > 0);
        if (d) d.__vs_pg = sig;
      } else {
        d = await postSinSeguir(d, pags[sig], "Page$" + sig);
        paginasDoc[sig] = d;
      }
      if (!d || !filas(d).length) {
        console.warn("Vive Seguro: no pude abrir la página", sig, "de la lista");
        break;
      }
      pagina = sig;
    }
    const pedidas = new Set(SOLO_ESTAS.map((n) => String(n).trim().toUpperCase()).filter(Boolean));
    const base = pedidas.size ? indice.filter((x) => pedidas.has(x.numero)) : indice;
    if (pedidas.size) {
      const faltan = [...pedidas].filter((n) => !base.some((x) => x.numero === n));
      if (faltan.length) console.warn("Vive Seguro: no están en la lista del portal:", faltan.join(", "));
    }
    const porHacer = LIMITE && !pedidas.size ? base.slice(0, LIMITE) : base;
    porHacerTodas = porHacer;

    // Fase 2: el formulario de cada póliza
    for (let i = 0; i < porHacer.length && !cancelado; i++) {
      const { numero, pagina: pg } = porHacer[i];
      say(`Póliza ${i + 1} de ${porHacer.length}: ${numero} (método ${metodo})<br>Formularios listos: ${detalles.length} · sin detalle: ${errores.length}`);
      let html = null;
      try {
        if (metodo === "rápido") {
          const listDoc = paginasDoc[pg] || document;
          const fila = filas(listDoc).find((r) => r.numero === numero);
          const det = fila && await detalleRapido(listDoc, fila);
          if (det) html = extraer(det);
          else if (++fallosRapido >= 2 && !detalles.length) {
            metodo = "ventana";
            console.info("Vive Seguro: el método rápido no funcionó en este portal; uso la ventana auxiliar.");
            errores.length = 0;
            i = -1; // vuelve a empezar con la ventana auxiliar
            continue;
          }
        }
        if (!html && metodo === "ventana") {
          if (!(await abrirAux())) {
            say("<b>Chrome bloqueó la ventana auxiliar.</b><br>Clic en el ícono de ventana bloqueada (barra de direcciones) › «Permitir siempre» y vuelve a pegar el código.");
            break;
          }
          html = await detalleAux(numero, pg);
        }
      } catch (e) {
        console.warn("Vive Seguro: error en", numero, e);
      }
      if (html && html.length) detalles.push({ numero, campos: html });
      else {
        errores.push(numero);
        const x = docDe();
        console.warn("Vive Seguro: sin formulario para", numero, "· método", metodo,
          x ? x.location.href + " · " + textoDe(x).slice(0, 300) : "");
      }
      await sleep(PAUSA_MS);
    }

    // Reintentos: las que salieron «sin detalle», empezando desde la lista recién cargada y con más espera
    for (let vuelta = 1; vuelta <= REINTENTOS && errores.length && !cancelado && metodo === "ventana"; vuelta++) {
      const pendientes = errores.splice(0);
      for (let k = 0; k < pendientes.length && !cancelado; k++) {
        const numero = pendientes[k];
        const pg = (porHacer.find((x) => x.numero === numero) || {}).pagina || 1;
        say(`Reintento ${vuelta}: ${k + 1} de ${pendientes.length} · ${numero}<br>Formularios listos: ${detalles.length}`);
        let html = null;
        try { html = await detalleAux(numero, pg, true); } catch (e) { console.warn("Vive Seguro: error en", numero, e); }
        if (html && html.length) detalles.push({ numero, campos: html });
        else {
          errores.push(numero);
          const x = docDe();
          console.warn("Vive Seguro: reintento", vuelta, "sin formulario para", numero,
            x ? x.location.href + " · " + textoDe(x).slice(0, 300) : "");
        }
        await sleep(PAUSA_MS * 2);
      }
    }

    // Fase 3: recibos de cada póliza (prima al cobro, fechas de pago y estatus)
    const urlPol = INCLUIR_PAGOS ? urlPoliza() : "";
    let rutaPoliza = !!urlPol, fallosRuta = 0, exitosRuta = 0;
    if (INCLUIR_PAGOS && !cancelado && porHacerTodas.length && urlPol && await abrirAux()) {
      for (let i = 0; i < porHacerTodas.length && !cancelado && rutaPoliza; i++) {
        const { numero } = porHacerTodas[i];
        say(`Pagos ${i + 1} de ${porHacerTodas.length}: ${numero} (Seguros › Póliza)<br>Renglones de pagos: ${pagos.length} · sin datos: ${sinPagos.length}`);
        let r = null;
        try { r = await pagosPorPoliza(numero, urlPol); } catch (e) { console.warn("Vive Seguro: pagos de", numero, e); }
        if (r && r.ok) {
          exitosRuta++;
          pagos.push(...r.filas);
          if (!r.filas.some((p) => p.fuente === "recibos" || p.fuente === "ingresos")) sinPagos.push(numero);
          else hechasRuta.add(numero);
        } else {
          sinPagos.push(numero);
          const x = docDe();
          console.warn("Vive Seguro: no pude abrir", numero, "en Seguros › Póliza ·", x ? x.location.href + " · " + textoDe(x).slice(0, 300) : "");
          if (++fallosRuta >= 3 && !exitosRuta) {
            rutaPoliza = false;
            console.info("Vive Seguro: la ruta Seguros › Póliza no funcionó; uso Consultas › Recibos.");
          }
        }
        await sleep(PAUSA_MS);
      }
    }
    // Consultas › Recibos para las que no salieron por la otra ruta
    const faltantes = porHacerTodas.filter((x) => !hechasRuta.has(x.numero));
    if (INCLUIR_PAGOS && !cancelado && faltantes.length) {
      sinPagos.length = 0;
      const url = urlRecibos();
      if (!url) {
        console.warn("Vive Seguro: no encontré «Consultas › Recibos» en el menú. Abre esa pantalla, toca una vez el marcador «Vive Seguro · recibos» (guarda la dirección) o escribe la dirección en URL_RECIBOS.");
        say("No encontré la pantalla de Recibos en el menú (ver consola). Descargo la cartera sin pagos.");
        await sleep(2500);
      } else if (await abrirAux()) {
        for (let i = 0; i < faltantes.length && !cancelado; i++) {
          const { numero } = faltantes[i];
          say(`Recibos ${i + 1} de ${faltantes.length}: ${numero}<br>Renglones de pagos: ${pagos.length} · sin recibos: ${sinPagos.length}`);
          let filasR = null;
          try { filasR = await recibosDe(numero, url); } catch (e) { console.warn("Vive Seguro: recibos de", numero, e); }
          if (filasR === null) {   // segundo intento desde la pantalla recién cargada
            try { const m = marcar(); win.location.href = url; await esperarNuevo(m, (x) => !!formRecibos(x), 30000); filasR = await recibosDe(numero, url); } catch (e) { /* */ }
          }
          if (filasR && filasR.length) pagos.push(...filasR);
          else sinPagos.push(numero);
          await sleep(PAUSA_MS);
        }
      }
    }
    // Fase 4: rechazos bancarios (una consulta para toda la cartera)
    if (INCLUIR_PAGOS && INCLUIR_RECHAZOS && !cancelado) {
      const url = urlRechazo();
      if (!url) console.warn("Vive Seguro: no encontré «Rechazo bancario» en el menú. Ábrela (Servicios › Portal › Consulta › Rechazo bancario) y toca el marcador «Vive Seguro · recibos»; así queda guardada para la próxima.");
      else if (await abrirAux()) {
        say(`Rechazos bancarios…<br>Renglones de pagos: ${pagos.length}`);
        let r = null;
        try { r = await rechazosTodos(url); } catch (e) { console.warn("Vive Seguro: rechazo bancario", e); }
        if (r) {
          const mias = new Set(Object.keys(filaDe));
          const filtro = r.filter((x) => !mias.size || mias.has(x.poliza));
          pagos.push(...filtro);
          console.info("Vive Seguro: rechazos bancarios leídos:", filtro.length);
        } else console.warn("Vive Seguro: la pantalla de Rechazo bancario no mostró la tabla.");
      }
    }
  } catch (e) {
    console.warn("Vive Seguro:", e);
    say("<b>" + e.message + "</b>");
  } finally {
    try { if (win) win.close(); } catch (e) { /* */ }
    const esc = (v) => String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
    const _d = new Date();
    const hoy = `${_d.getFullYear()}-${String(_d.getMonth() + 1).padStart(2, "0")}-${String(_d.getDate()).padStart(2, "0")}`;
    // contratante: el portal a veces pone el número de póliza; usamos el de la lista
    const fichas = detalles.map(({ numero, campos }) => {
      const v = {};
      campos.forEach((c) => { v[c.clave] = c; });
      const lista_ = filaDe[numero] || [];
      if (v.contratante && (!v.contratante.valor.length || POLIZA.test(v.contratante.valor.join("")))) {
        v.contratante.valor = lista_[1] ? [lista_[1]] : [];
      }
      return { numero, campos, v, lista: lista_ };
    });
    const txt = (f, k) => (f.v[k] ? f.v[k].valor.join(" ") : "");
    const asegurados = (f) => {
      const n = f.v.asegurados ? f.v.asegurados.valor : [], b = f.v["fecha de nacimiento"] ? f.v["fecha de nacimiento"].valor : [];
      return n.map((x, i) => ({ nombre: x.replace(/^\*\s*/, ""), titular: x.trim().startsWith("*"), nac: b[i] || "" }));
    };
    const COLS = [
      ["Póliza", (f) => f.numero], ["Estatus", (f) => txt(f, "estatus")], ["Tipo de seguro", (f) => txt(f, "tipo de seguro")],
      ["Plan", (f) => txt(f, "plan")], ["Suma asegurada", (f) => txt(f, "suma asegurada")], ["Moneda", (f) => txt(f, "moneda")],
      ["Fecha emisión", (f) => txt(f, "fecha emision")], ["Forma de pago", (f) => txt(f, "forma de pago")],
      ["Medio de cobro", (f) => txt(f, "medio de cobro")], ["Banco", (f) => txt(f, "banco")], ["Día de cobro", (f) => txt(f, "dia de cobro")],
      ["Agente", (f) => txt(f, "agente").replace(/\s*\d{3,}\s*$/, "")],
      ["Clave de agente", (f) => (txt(f, "agente").match(/(\d{3,})\s*$/) || ["", ""])[1]], ["Contratante", (f) => txt(f, "contratante")],
      ["Asegurado principal", (f) => (asegurados(f).find((x) => x.titular) || {}).nombre || f.lista[2] || ""],
      ["Asegurados (* = principal)", (f) => asegurados(f).map((x) => `${x.titular ? "*" : ""}${x.nombre} (${x.nac})`).join("; ")],
      ["Calle y número", (f) => txt(f, "calle y numero")], ["Colonia", (f) => txt(f, "colonia")],
      ["Ciudad o municipio", (f) => txt(f, "ciudad o municipio")], ["Estado", (f) => txt(f, "estado")],
      ["Código postal", (f) => txt(f, "codigo postal")], ["País", (f) => txt(f, "pais")],
      ["Correo electrónico", (f) => txt(f, "correo electronico")], ["Teléfono particular", (f) => txt(f, "telefono particular")],
      ["Teléfono oficina", (f) => txt(f, "telefono oficina")],
    ];
    const csvCelda = (v) => '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"';
    const csv = "\ufeff" + [COLS.map((c) => csvCelda(c[0])).join(",")]
      .concat(fichas.map((f) => COLS.map((c) => csvCelda(c[1](f))).join(","))).join("\r\n");
    const nombre = `vive_seguro_cartera_smnyl_${hoy}.csv`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    a.download = nombre;
    document.body.appendChild(a);
    a.click();
    if (pagos.length) {
      const vistos = new Set();
      const unicos = pagos.filter((r) => {
        const k = COLS_PAGOS.map((c) => r[c] || "").join("|");
        if (vistos.has(k)) return false;
        vistos.add(k);
        return true;
      });
      const csvP = "\ufeff" + [COLS_PAGOS.join(",")].concat(unicos.map((r) => COLS_PAGOS.map((c) => csvCelda(r[c])).join(","))).join("\r\n");
      const b = document.createElement("a");
      b.href = URL.createObjectURL(new Blob([csvP], { type: "text/csv;charset=utf-8" }));
      b.download = `vive_seguro_pagos_smnyl_${hoy}.csv`;
      document.body.appendChild(b);
      setTimeout(() => b.click(), 1200);
    }
    if (sinPagos.length) console.log("Vive Seguro · pólizas sin recibos en el portal:", sinPagos.join(", "));
    say(`Listo: ${lista.length} pólizas en la lista, <b>${fichas.length} formularios</b>` +
      (INCLUIR_PAGOS ? `, <b>${pagos.length} renglones de pagos</b>` + (sinPagos.length ? ` (${sinPagos.length} sin recibos)` : "") : "") +
      (errores.length ? `, ${errores.length} sin detalle (ver consola)` : "") +
      ` · método ${metodo}.<br>Se descargó <b>${nombre}</b>` + (pagos.length ? ` y <b>vive_seguro_pagos_smnyl_${hoy}.csv</b>` : "") +
      `. Súbelos juntos en Vive Seguro › Cobranza › Actualizar desde Seguros Monterrey.`);
    if (errores.length) console.log("Vive Seguro · pólizas sin detalle:", errores.join(", "));
  }
})();
