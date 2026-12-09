/*
 * Vive Seguro · Recibos y cobranza del portal de agentes Seguros Monterrey (SMNYL) · v1
 *
 * Úsalo con el RESULTADO en pantalla de:
 *   • Consultas › Recibos (Gastos Médicos o Vida; por póliza o con filtros), o
 *   • Consulta de Cobranza Referenciada (todos los conductos de cobro).
 *
 * Lee la tabla visible y la va JUNTANDO en este navegador: puedes correrlo en varias consultas
 * (GMM, Vida, cobranza, otra póliza…) y al final pulsar «Descargar .csv» para subirlo a Vive Seguro
 * (Cobranza › Actualizar desde Seguros Monterrey).
 *
 * Toma: póliza, ramo, recibo, vencimiento, conducto/subconducto, moneda, contratante, prima al cobro,
 * fecha límite, fecha y centro de pago, estatus, estatus de cobranza, fecha / número / importe /
 * estatus del último intento. NO toma tarjeta / CLABE, teléfono ni correo.
 * No guarda ni envía tu contraseña y no manda datos a ningún sitio: solo descarga un archivo.
 *
 * Uso: abre la consola (Cmd + Option + J), pega este código y Enter. O usa el marcador de Vive Seguro.
 */
(() => {
  const STORE = "vive_seguro_recibos_smnyl";
  const COLS = ["fuente", "poliza", "ramo", "recibo", "fecha_vencimiento", "conducto", "subconducto", "tipo_recibo",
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
    "numero de intento": "numero_intento", "importe ultimo intento mn": "importe_ultimo_intento", "importe ultimo intento m n": "importe_ultimo_intento",
    "importe ultimo intento": "importe_ultimo_intento", "estatus ultimo intento": "estatus_ultimo_intento",
    "en proceso": "en_proceso", "fecha de procesamiento": "fecha_procesamiento",
    // Vida flexible / universal: «Detalle Ingresos» y «Periodos»
    "fecha de ingreso": "fecha_ingreso", "importe pagado": "importe_pagado", "moneda pago": "moneda",
    "tipo cambio del pago": "tipo_cambio", "tipo de cambio": "tipo_cambio", "importe udi": "importe_udi",
    "tipo de pago": "tipo_pago", "anualidad": "anualidad", "desde": "desde", "hasta": "hasta",
    "prima basica": "prima_basica", "prima adicional": "prima_adicional", "pagos ingresados": "pagos_ingresados",
  };
  const FECHA = /\b\d{1,2}\/\d{1,2}\/\d{4}\b/;
  const POLIZA = /\b([A-Z]{2}\d{7,12})\b/;
  const norm = (t) => (t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z ]/g, " ").replace(/\s+/g, " ").trim();
  const txt = (el) => (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();

  // documentos: la página y sus marcos (el portal a veces usa frames)
  const docs = [document];
  document.querySelectorAll("iframe, frame").forEach((f) => { try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) { /* otro dominio */ } });

  const nuevos = [];
  let fuenteVista = "";
  docs.forEach((doc) => {
   const pm = txt(doc.body || doc.documentElement).match(/n[uú]mero de p[oó]liza\s*:?\s*([A-Z]{2}\d{7,12})/i);
   const polizaPagina = pm ? pm[1].toUpperCase() : "";
   doc.querySelectorAll("table").forEach((table) => {
    let header = null; let fuente = null;
    [...table.rows].forEach((tr) => {
      if (tr.closest("table") !== table) return;
      const cells = [...tr.cells];
      if (!header) {
        const cols = cells.map((c) => HEAD[norm(txt(c))] || null);
        const set = new Set(cols.filter(Boolean));
        if (set.has("fecha_ingreso")) fuente = "ingresos";
        else if (set.has("anualidad") && (set.has("prima_basica") || set.has("pagos_ingresados"))) fuente = "periodo";
        else if (!set.has("poliza") && !polizaPagina) return;
        else if (["estatus_cobranza", "numero_intento", "estatus_ultimo_intento", "fecha_ultimo_intento"].some((c) => set.has(c))) fuente = "cobranza";
        else if (["prima_al_cobro", "fecha_pago", "fecha_limite_pago"].some((c) => set.has(c))) fuente = "recibos";
        if (fuente) { header = cols; fuenteVista = fuente; }
        return;
      }
      const row = { fuente };
      header.forEach((col, i) => { if (col && cells[i]) row[col] = txt(cells[i]); });
      const m = (row.poliza || "").toUpperCase().match(POLIZA) || polizaPagina.match(POLIZA);
      if (!m) return;
      row.poliza = m[1];
      if (fuente === "ingresos" && !FECHA.test(row.fecha_ingreso || "")) return;   // renglón «Total»
      if (fuente === "periodo" && !FECHA.test(row.desde || "")) return;
      nuevos.push(row);
    });
   });
  });

  // recuerda dónde está «Consultas › Recibos» para la descarga completa de cartera (v9)
  if (nuevos.some((r) => r.fuente === "recibos")) {
    try { localStorage.setItem("vive_seguro_smnyl_url_recibos", location.href.split("#")[0]); } catch (e) { /* */ }
  }
  if ([...document.querySelectorAll("a, input[type='submit'], input[type='button']")].some((b) => /recibos\s*\/?\s*aportaciones|rechazo bancario/i.test(b.value || b.textContent || ""))) {
    try { localStorage.setItem("vive_seguro_smnyl_url_poliza", location.href.split("#")[0]); } catch (e) { /* */ }
  }
  // «Servicios › Portal › Consulta › Rechazo bancario»
  const POLIZA_EN = POLIZA;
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
          const cols = cells.map((c) => HEAD_RECHAZO[norm(txt(c))] || null);
          const set = new Set(cols.filter(Boolean));
          if (set.has("fecha_ultimo_intento") && set.size >= 2 && cells.length <= 20) header = cols;
          return;
        }
        const row = { fuente: "cobranza" };
        header.forEach((col, i) => { if (col && cells[i]) row[col] = txt(cells[i]); });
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

  const esRechazo = docs.some((d) => /rechazo bancario/i.test(txt(d.body || d.documentElement)));
  if (esRechazo && !nuevos.length) {
    docs.forEach((d) => nuevos.push(...leerRechazos(d)));
    if (nuevos.length) fuenteVista = "rechazo";
  }
  if (esRechazo) {
    try { localStorage.setItem("vive_seguro_smnyl_url_rechazo", location.href.split("#")[0]); } catch (e) { /* */ }
  }
  let guardados = [];
  try { guardados = JSON.parse(localStorage.getItem(STORE) || "[]"); } catch (e) { guardados = []; }
  const llave = (r) => [r.fuente, r.poliza, r.recibo, r.fecha_vencimiento, r.fecha_ultimo_intento, r.importe_ultimo_intento, r.prima_al_cobro, r.fecha_ingreso, r.importe_pagado, r.desde].join("|");
  const mapa = new Map(guardados.map((r) => [llave(r), r]));
  nuevos.forEach((r) => mapa.set(llave(r), r));
  const todos = [...mapa.values()];
  try { localStorage.setItem(STORE, JSON.stringify(todos)); } catch (e) { /* sin almacenamiento: se descarga igual */ }

  const csvCell = (v) => '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"';
  const descargar = () => {
    const lines = [COLS.join(",")].concat(todos.map((r) => COLS.map((c) => csvCell(r[c])).join(",")));
    const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "vive_seguro_recibos_smnyl_" + new Date().toISOString().slice(0, 10) + ".csv";
    document.body.appendChild(a); a.click(); a.remove();
  };

  const old = document.getElementById("vs_recibos_panel");
  if (old) old.remove();
  const panel = document.createElement("div");
  panel.id = "vs_recibos_panel";
  panel.style.cssText = "position:fixed;z-index:99999;right:16px;bottom:16px;background:#4b2a7b;color:#fff;" +
    "font:14px Arial;padding:14px 16px;border-radius:10px;box-shadow:0 4px 16px rgba(0,0,0,.3);max-width:380px;line-height:1.45";
  const polizas = new Set(todos.map((r) => r.poliza)).size;
  const deRecibos = todos.filter((r) => r.fuente === "recibos").length;
  const deCobranza = todos.filter((r) => r.fuente === "cobranza").length;
  const deIngresos = todos.filter((r) => r.fuente === "ingresos").length;
  const NOMBRE = { recibos: "consulta de recibos", cobranza: "cobranza referenciada", rechazo: "rechazo bancario", ingresos: "detalle de ingresos", periodo: "periodos" };
  panel.innerHTML = "<b>Vive Seguro · recibos y cobranza</b><br>" +
    (nuevos.length
      ? "Leí <b>" + nuevos.length + "</b> renglones de esta pantalla (" + (NOMBRE[fuenteVista] || "") + ")."
      : "<span style='color:#ffd27a'>No encontré la tabla de recibos ni de cobranza en esta pantalla. Primero da clic en Aceptar para ver el resultado.</span>") +
    "<br>Llevas <b>" + todos.length + "</b> renglones de <b>" + polizas + "</b> pólizas (" + deRecibos + " recibos · " + deCobranza + " de cobranza · " + deIngresos + " ingresos)." +
    "<br><small>Puedes hacer otra consulta y volver a correr el script; se van juntando.</small>" +
    "<div style='margin-top:10px;display:flex;gap:8px;flex-wrap:wrap'>" +
    "<button id='vs_r_dl' style='background:#1ad3b1;color:#102;border:0;border-radius:6px;padding:7px 12px;font-weight:bold;cursor:pointer'>Descargar .csv</button>" +
    "<button id='vs_r_clr' style='background:transparent;color:#fff;border:1px solid #fff;border-radius:6px;padding:7px 12px;cursor:pointer'>Empezar de cero</button>" +
    "<button id='vs_r_x' style='background:transparent;color:#ffd27a;border:0;cursor:pointer'>Cerrar</button></div>";
  document.body.appendChild(panel);
  document.getElementById("vs_r_dl").onclick = () => { if (!todos.length) return; descargar(); };
  document.getElementById("vs_r_clr").onclick = () => {
    try { localStorage.removeItem(STORE); } catch (e) { /* nada */ }
    panel.innerHTML = "<b>Vive Seguro</b><br>Listo, empezamos de cero. Haz la consulta y vuelve a correr el script.";
    setTimeout(() => panel.remove(), 4000);
  };
  document.getElementById("vs_r_x").onclick = () => panel.remove();
})();
