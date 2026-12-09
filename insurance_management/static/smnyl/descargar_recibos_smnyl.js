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
        else if (!set.has("poliza")) return;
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
  const NOMBRE = { recibos: "consulta de recibos", cobranza: "cobranza referenciada", ingresos: "detalle de ingresos", periodo: "periodos" };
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
