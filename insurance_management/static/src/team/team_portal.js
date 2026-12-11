/** @odoo-module **/
// Portal del equipo de seguros: arrastrar y soltar en los tableros, "mover a" en el celular,
// búsqueda de pólizas, ofertas por ramo, requisitos del trámite y subida automática de carátulas.

async function rpc(url, params) {
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ jsonrpc: "2.0", method: "call", params }),
    });
    const data = await response.json();
    if (data.error) {
        throw new Error((data.error.data && data.error.data.message) || data.error.message || "Error");
    }
    return data.result;
}

function toast(message) {
    let el = document.querySelector(".o_it_toast");
    if (!el) {
        el = document.createElement("div");
        el.className = "o_it_toast";
        el.setAttribute("role", "status");
        document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.remove("show"), 2800);
}

function refreshCounts(board) {
    board.querySelectorAll(".o_it_col").forEach((col) => {
        const counter = col.querySelector(".o_it_col_head b");
        const cards = col.querySelectorAll(".o_it_card").length;
        if (counter) {
            counter.textContent = cards;
        }
        const empty = col.querySelector(".o_it_col_empty");
        if (empty) {
            empty.hidden = cards > 0;
        }
    });
}

function columnIds(body) {
    return [...body.querySelectorAll(".o_it_card[data-id]")].map((c) => Number(c.dataset.id));
}

function syncMoveSelect(card, column) {
    const select = card.querySelector(".o_it_move");
    if (select) {
        select.value = "";
        [...select.options].forEach((opt) => (opt.hidden = opt.value === column));
    }
}

// Guarda en el servidor dónde quedó la ficha. Si falla, la regresa a su lugar.
async function saveCard(board, card, column, { origin, originNext, order, position } = {}) {
    refreshCounts(board);
    card.classList.add("o_it_saving");
    const revert = () => {
        if (origin) {
            origin.insertBefore(card, originNext && originNext.parentElement === origin ? originNext : null);
            refreshCounts(board);
        }
    };
    try {
        const params = { block: board.dataset.block, record_id: Number(card.dataset.id), column };
        if (order) {
            params.order = order;
        }
        if (position) {
            params.position = position;
        }
        const result = await rpc("/equipo/api/mover", params);
        if (!result.ok) {
            revert();
            toast(result.error);
            return;
        }
        syncMoveSelect(card, column);
        toast(origin && origin !== card.parentElement ? "Listo, se movió." : "Listo, quedó en ese lugar.");
    } catch {
        revert();
        toast("Sin conexión: no se guardó. Intenta de nuevo.");
    } finally {
        card.classList.remove("o_it_saving");
    }
}

// «Mover a» (celular): otra etapa, o al principio / final de la misma etapa.
async function moveCard(board, card, column) {
    const origin = card.parentElement;
    const originNext = card.nextSibling;
    const current = card.closest(".o_it_col").dataset.column;
    if (column === "__top" || column === "__bottom") {
        if (column === "__top") {
            origin.prepend(card);
        } else {
            origin.insertBefore(card, origin.querySelector(".o_it_col_empty"));
        }
        return saveCard(board, card, current, { origin, originNext, order: columnIds(origin) });
    }
    const target = board.querySelector(`.o_it_col[data-column="${column}"] .o_it_col_body`);
    if (!target || target === origin) {
        return;
    }
    target.prepend(card);
    return saveCard(board, card, column, { origin, originNext, position: "top" });
}

// La ficha que queda justo debajo del puntero (para soltar entre dos fichas).
function cardBelow(body, y) {
    let best = null;
    let bestOffset = -Infinity;
    for (const card of body.querySelectorAll(".o_it_card:not(.o_it_dragging)")) {
        const box = card.getBoundingClientRect();
        const offset = y - box.top - box.height / 2;
        if (offset < 0 && offset > bestOffset) {
            bestOffset = offset;
            best = card;
        }
    }
    return best;
}

function setupBoard(board) {
    let dragged = null;
    let origin = null;
    let originNext = null;
    let dropped = false;
    const sortable = ["procedure", "claim"].includes(board.dataset.block);
    board.addEventListener("dragstart", (ev) => {
        const card = ev.target.closest(".o_it_card[draggable='true']");
        if (!card) {
            return;
        }
        dragged = card;
        origin = card.parentElement;
        originNext = card.nextSibling;
        dropped = false;
        card.classList.add("o_it_dragging");
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", card.dataset.id);
    });
    board.addEventListener("dragend", () => {
        if (dragged) {
            dragged.classList.remove("o_it_dragging");
            if (!dropped && sortable && origin) {
                // arrastre cancelado: vuelve a donde estaba
                origin.insertBefore(dragged, originNext && originNext.parentElement === origin ? originNext : null);
                refreshCounts(board);
            }
        }
        dragged = null;
        board.querySelectorAll(".o_it_drop_target").forEach((c) => c.classList.remove("o_it_drop_target"));
    });
    board.addEventListener("dragover", (ev) => {
        const col = ev.target.closest(".o_it_col");
        if (!dragged || !col) {
            return;
        }
        ev.preventDefault();
        board.querySelectorAll(".o_it_drop_target").forEach((c) => c !== col && c.classList.remove("o_it_drop_target"));
        col.classList.add("o_it_drop_target");
        if (sortable) {
            // vista previa en vivo: la ficha se acomoda donde va a quedar
            const body = col.querySelector(".o_it_col_body");
            const below = cardBelow(body, ev.clientY);
            const anchor = below || body.querySelector(".o_it_col_empty");
            if (anchor ? dragged.nextSibling !== anchor || dragged.parentElement !== body : dragged.parentElement !== body) {
                body.insertBefore(dragged, anchor);
            }
        }
    });
    board.addEventListener("drop", (ev) => {
        const col = ev.target.closest(".o_it_col");
        if (!dragged || !col) {
            return;
        }
        ev.preventDefault();
        dropped = true;
        col.classList.remove("o_it_drop_target");
        if (!sortable) {
            const target = col.querySelector(".o_it_col_body");
            if (target === origin) {
                return;
            }
            target.prepend(dragged);
            saveCard(board, dragged, col.dataset.column, { origin, originNext });
            return;
        }
        const body = col.querySelector(".o_it_col_body");
        if (body === origin && dragged.nextSibling === originNext) {
            return; // quedó igual
        }
        saveCard(board, dragged, col.dataset.column, { origin, originNext, order: columnIds(body) });
    });
    board.addEventListener("change", (ev) => {
        const select = ev.target.closest(".o_it_move");
        if (!select || !select.value) {
            return;
        }
        moveCard(board, select.closest(".o_it_card"), select.value);
    });
    // Evita que un arrastre abra la tarjeta
    board.addEventListener("click", (ev) => {
        if (ev.target.closest(".o_it_dragging")) {
            ev.preventDefault();
        }
    });
}

function setupPolicySearch(input) {
    const form = input.closest("form");
    const hidden = form.querySelector(".o_it_policy_id");
    const list = document.getElementById(input.getAttribute("list"));
    const sync = () => {
        const option = [...list.options].find((o) => o.value === input.value);
        hidden.value = option ? option.dataset.id : "";
        input.setCustomValidity(input.required && input.value && !option ? "Elige una póliza de la lista." : "");
        const insured = form.querySelector(".o_it_insured");
        if (option && insured && !insured.value && option.dataset.insured) {
            insured.value = option.dataset.insured;
        }
    };
    input.addEventListener("input", sync);
    input.addEventListener("change", sync);
}

// Buscador desplegable de pólizas / contratantes: al tocar muestra la lista y filtra mientras escribes.
function setupCombo(box) {
    const input = box.querySelector(".o_it_combo_input");
    const hidden = box.querySelector(".o_it_combo_id");
    const list = box.querySelector(".o_it_combo_list");
    const kind = box.dataset.kind;
    const form = box.closest("form");
    const fill = (selector, value, force) => {
        const el = selector && form.querySelector(selector);
        if (el && value && (force || !el.value)) {
            el.value = value;
        }
    };
    let items = [];
    let active = -1;
    let timer = null;
    let seq = 0;
    const close = () => {
        list.hidden = true;
        input.setAttribute("aria-expanded", "false");
        active = -1;
    };
    const validity = () => {
        if (kind === "policy" && box.dataset.required) {
            input.setCustomValidity(hidden.value ? "" : "Elige una póliza de la lista.");
        }
    };
    const choose = (item) => {
        if (kind === "policy") {
            input.value = `${item.name} · ${item.contractor}`;
            hidden.value = item.id;
            fill(box.dataset.fillContractor, item.contractor, true);
            fill(box.dataset.fillInsured, item.insured, false);
            fill(box.dataset.fillPhone, item.phone, false);
        } else {
            input.value = item.name;
            fill(box.dataset.fillPhone, item.phone, false);
        }
        validity();
        close();
        input.dispatchEvent(new Event("vs:chosen", { bubbles: true }));
    };
    const render = () => {
        list.innerHTML = "";
        if (!items.length) {
            const li = document.createElement("li");
            li.className = "o_it_combo_empty";
            if (kind === "policy" && box.dataset.manual && input.value.trim()) {
                li.textContent = `No está en Vive Seguro: se guardará «${input.value.trim()}» como número de póliza (otra aseguradora).`;
            } else {
                li.textContent = kind === "policy" ? "No hay pólizas con ese dato" : "Sin coincidencias: se registrará como contratante nuevo";
            }
            list.appendChild(li);
        }
        items.forEach((item, index) => {
            const li = document.createElement("li");
            li.setAttribute("role", "option");
            li.className = index === active ? "active" : "";
            if (kind === "policy") {
                li.innerHTML = "<b></b><span></span><small></small>";
                li.querySelector("b").textContent = item.name;
                li.querySelector("span").textContent = item.contractor + (item.insured && item.insured !== item.contractor ? ` · Aseg. ${item.insured}` : "");
                li.querySelector("small").textContent = [item.product, item.status].filter(Boolean).join(" · ");
            } else {
                li.innerHTML = "<b></b><small></small>";
                li.querySelector("b").textContent = item.name;
                li.querySelector("small").textContent = item.phone || "";
            }
            li.addEventListener("mousedown", (ev) => {
                ev.preventDefault();
                choose(item);
            });
            list.appendChild(li);
        });
        list.hidden = false;
        input.setAttribute("aria-expanded", "true");
    };
    const search = async () => {
        const mine = ++seq;
        const url = kind === "policy" ? "/equipo/api/polizas" : "/equipo/api/contactos";
        let result;
        try {
            result = await rpc(url, { block: box.dataset.block, q: kind === "policy" && hidden.value ? "" : input.value });
        } catch {
            return;
        }
        if (mine !== seq || document.activeElement !== input) {
            return;
        }
        items = (result && result.items) || [];
        active = -1;
        render();
    };
    input.addEventListener("focus", () => {
        if (kind === "policy" && hidden.value) {
            input.select();
        }
        search();
    });
    input.addEventListener("input", () => {
        if (kind === "policy") {
            hidden.value = "";
            validity();
        }
        clearTimeout(timer);
        timer = setTimeout(search, 200);
    });
    input.addEventListener("keydown", (ev) => {
        if (list.hidden || !items.length) {
            return;
        }
        if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            active = (active + (ev.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
            render();
        } else if (ev.key === "Enter") {
            ev.preventDefault();
            choose(items[active >= 0 ? active : 0]);
        } else if (ev.key === "Escape") {
            close();
        }
    });
    input.addEventListener("blur", () => {
        setTimeout(close, 120);
        // si escribió el número completo de una póliza, se elige sola
        if (kind === "policy" && !hidden.value && input.value) {
            const typed = input.value.trim().toUpperCase();
            const exact = items.find((item) => item.name.toUpperCase() === typed);
            if (exact) {
                choose(exact);
            }
        }
    });
    validity();
}

function setupOffers(form) {
    const ramo = form.querySelector(".o_it_ramo");
    const offer = form.querySelector(".o_it_offer");
    if (!ramo || !offer) {
        return;
    }
    const filter = () => {
        [...offer.options].forEach((opt) => {
            if (opt.value) {
                opt.hidden = Boolean(ramo.value) && opt.dataset.ramo !== ramo.value;
            }
        });
        if (offer.selectedOptions[0] && offer.selectedOptions[0].hidden) {
            offer.value = "";
        }
    };
    ramo.addEventListener("change", filter);
    filter();
}

function setupRequirements(form) {
    const box = form.querySelector(".o_it_req");
    if (!box) {
        return;
    }
    const other = form.querySelector(".o_it_other_field");
    const show = () => {
        const checked = form.querySelector("input[name='type_id']:checked");
        const text = checked ? checked.dataset.req : "";
        box.querySelector("span").textContent = text || "";
        box.classList.toggle("d-none", !text);
        if (other) {
            const isOther = Boolean(checked && checked.dataset.other);
            other.classList.toggle("d-none", !isOther);
            const input = other.querySelector("input");
            input.required = isOther;
            if (isOther && document.activeElement === checked) {
                input.focus();
            }
        }
    };
    form.addEventListener("change", (ev) => ev.target.name === "type_id" && show());
    show();
}

// Dictado por voz (Chrome, Edge, Safari y Android): escribe en la nota lo que se va diciendo.
function setupMic(btn) {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
        btn.hidden = true;
        return;
    }
    let rec = null;
    btn.addEventListener("click", () => {
        const area = document.getElementById(btn.dataset.target);
        if (!area) {
            return;
        }
        if (rec) {
            rec.stop();
            return;
        }
        rec = new Recognition();
        rec.lang = document.documentElement.lang && document.documentElement.lang.startsWith("es")
            ? document.documentElement.lang.replace("_", "-") : "es-MX";
        rec.continuous = true;
        rec.interimResults = true;
        const base = area.value ? area.value.replace(/\s*$/, " ") : "";
        rec.onresult = (ev) => {
            let finalText = "";
            let interim = "";
            for (let i = 0; i < ev.results.length; i++) {
                const text = ev.results[i][0].transcript;
                if (ev.results[i].isFinal) {
                    finalText += text;
                } else {
                    interim += text;
                }
            }
            area.value = base + finalText + interim;
        };
        rec.onerror = (ev) => {
            toast(ev.error === "not-allowed" || ev.error === "service-not-allowed"
                ? "Permite el uso del micrófono en el navegador para dictar."
                : "No se pudo dictar. Intenta de nuevo.");
        };
        rec.onend = () => {
            btn.classList.remove("o_it_listening");
            btn.setAttribute("aria-label", "Dictar por voz");
            rec = null;
        };
        try {
            rec.start();
            btn.classList.add("o_it_listening");
            btn.setAttribute("aria-label", "Detener dictado");
            toast("Te escucho… toca el micrófono otra vez para terminar.");
        } catch {
            rec = null;
        }
    });
}

// Archivos: cada vez que eliges, se SUMAN a los ya elegidos (sin límite de cantidad); lista con «quitar».
const MAX_FILE_MB = 15;
function setupFilePicker(input) {
    if (typeof DataTransfer === "undefined") {
        return;
    }
    const store = new DataTransfer();
    const list = document.createElement("ul");
    list.className = "o_it_filelist";
    input.insertAdjacentElement("afterend", list);
    const render = () => {
        list.innerHTML = "";
        [...store.files].forEach((file, index) => {
            const li = document.createElement("li");
            const big = file.size > MAX_FILE_MB * 1024 * 1024;
            li.className = big ? "o_it_file_big" : "";
            li.innerHTML = `<i class="fa fa-file-o" aria-hidden="true"></i><span></span><small></small>
                <button type="button" class="o_it_x" aria-label="Quitar"><i class="fa fa-times"></i></button>`;
            li.querySelector("span").textContent = file.name;
            li.querySelector("small").textContent = big
                ? `pasa de ${MAX_FILE_MB} MB`
                : `${Math.max(1, Math.round(file.size / 1024))} KB`;
            li.querySelector("button").addEventListener("click", () => {
                store.items.remove(index);
                input.files = store.files;
                render();
            });
            list.appendChild(li);
        });
        if (store.files.length) {
            const total = document.createElement("li");
            total.className = "o_it_file_total";
            total.textContent = `${store.files.length} archivo(s) listo(s). Puedes elegir más y se suman.`;
            list.appendChild(total);
        }
    };
    input.addEventListener("change", () => {
        const known = new Set([...store.files].map((f) => `${f.name}|${f.size}`));
        [...input.files].forEach((file) => {
            if (!known.has(`${file.name}|${file.size}`)) {
                store.items.add(file);
            }
        });
        input.files = store.files;
        render();
    });
}

// ------------------------------------------------------------------ navegación
// Regla: toda pantalla tiene «Regresar» y regresa a la pantalla anterior con sus filtros.
const NO_BACK_TO = /\/(editar|nuevo|eliminar|estado|pago|nota|enviado|pagado)(\/|\?|$)/;

function cleanUrl(url) {
    try {
        const u = new URL(url, location.origin);
        u.searchParams.delete("ok");
        u.searchParams.delete("error");
        return u.pathname + (u.searchParams.toString() ? "?" + u.searchParams.toString() : "");
    } catch {
        return url;
    }
}

function canGoBack() {
    const ref = document.referrer || "";
    if (!ref.startsWith(location.origin + "/equipo") || history.length < 2) {
        return false;
    }
    const prev = cleanUrl(ref);
    return prev !== cleanUrl(location.href) && !NO_BACK_TO.test(new URL(ref).pathname);
}

function setupNavigation(root) {
    const main = root.querySelector(".o_it_main");
    const path = location.pathname.replace(/\/$/, "");
    if (main && path !== "/equipo" && !main.querySelector(".o_it_back")) {
        const back = document.createElement("a");
        back.className = "o_it_back";
        back.href = "/equipo";
        back.innerHTML = '<i class="fa fa-arrow-left"></i> Regresar';
        main.prepend(back);
    }
    root.addEventListener("click", (ev) => {
        const link = ev.target.closest("a[href]");
        if (!link || ev.defaultPrevented || ev.metaKey || ev.ctrlKey) {
            return;
        }
        const href = link.getAttribute("href");
        // Documentos: se abren en el visor, que siempre tiene «Regresar»
        if (/^\/equipo\/(archivo|pdf)\//.test(href) && !link.hasAttribute("data-direct")) {
            ev.preventDefault();
            const here = location.pathname + location.search;
            location.href = `/equipo/ver?u=${encodeURIComponent(href.split("?")[0])}&volver=${encodeURIComponent(cleanUrl(here))}`;
            return;
        }
        if (link.classList.contains("o_it_back") && canGoBack()) {
            ev.preventDefault();
            history.back();
        }
    });
}

// ------------------------------------------------------------------ mensajes masivos
function setupMessages(root) {
    const form = root.querySelector(".o_it_msg_form");
    if (form) {
        const boxes = () => [...form.querySelectorAll("input[name='partner_ids']:not(:disabled)")];
        const count = form.querySelector(".o_it_msg_count");
        const submit = form.querySelector(".o_it_msg_preview");
        const okMail = (v) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test((v || "").trim());
        form.querySelectorAll(".o_it_mail_edit").forEach((btn) =>
            btn.addEventListener("click", () => {
                const box = btn.closest(".o_it_msg_mail");
                const input = box.querySelector(".o_it_mail_in");
                input.disabled = false;
                input.classList.remove("d-none");
                box.querySelector(".o_it_mail_txt").classList.add("d-none");
                btn.classList.add("d-none");
                input.focus();
            })
        );
        form.querySelectorAll(".o_it_mail_in").forEach((input) =>
            input.addEventListener("input", () => {
                const row = input.closest(".o_it_msg_row");
                const check = row.querySelector("input[name='partner_ids']");
                const valid = okMail(input.value);
                input.classList.toggle("is-invalid", !!input.value.trim() && !valid);
                if (row.classList.contains("o_it_nomail")) {
                    check.disabled = !valid;
                    check.checked = valid;
                }
                refresh();
            })
        );
        const refresh = () => {
            const n = boxes().filter((b) => b.checked).length;
            if (count) {
                count.textContent = n;
            }
            if (submit) {
                submit.disabled = !n;
            }
        };
        form.addEventListener("change", refresh);
        form.addEventListener("submit", (ev) => {
            const bad = [...form.querySelectorAll(".o_it_mail_in:not(:disabled)")].find((i) => i.value.trim() && !okMail(i.value));
            if (bad) {
                ev.preventDefault();
                bad.classList.add("is-invalid");
                bad.focus();
            }
        });
        form.querySelectorAll("[data-check]").forEach((btn) =>
            btn.addEventListener("click", () => {
                boxes().forEach((b) => (b.checked = btn.dataset.check === "all"));
                refresh();
            })
        );
        refresh();
    }
    const text = root.querySelector(".o_it_wa_text");
    root.querySelectorAll(".o_it_wa_send").forEach((btn) =>
        btn.addEventListener("click", (ev) => {
            ev.preventDefault();
            let phone = (btn.dataset.phone || "").replace(/\D/g, "");
            if (phone.length === 10) {
                phone = "52" + phone;
            }
            const body = ((text && text.value) || "").replaceAll("{nombre}", btn.dataset.name || "");
            window.open(`https://wa.me/${phone}?text=${encodeURIComponent(body)}`, "_blank", "noopener");
            logWhatsapp(btn.dataset.log, body);
            btn.closest(".o_it_msg_row").classList.add("o_it_done");
            btn.innerHTML = '<i class="fa fa-check"></i> Abierto';
        })
    );
}

// WhatsApp abierto con mensaje → nota en el chatter del registro (data-log="modelo,id")
function logWhatsapp(ref, text) {
    if (!ref || !text) {
        return;
    }
    const tokenInput = document.querySelector("input[name='csrf_token']");
    const token = (tokenInput && tokenInput.value) || (window.odoo && window.odoo.csrf_token) || "";
    const data = new FormData();
    data.append("ref", ref);
    data.append("text", text);
    data.append("csrf_token", token);
    try {
        if (!(navigator.sendBeacon && navigator.sendBeacon("/equipo/registrar-whatsapp", data))) {
            fetch("/equipo/registrar-whatsapp", { method: "POST", body: data, credentials: "same-origin", keepalive: true });
        }
    } catch (e) {
        /* la bitácora no debe estorbar el envío */
    }
}

function setupWhatsappLog(root) {
    root.addEventListener("click", (ev) => {
        const a = ev.target.closest("a[data-log][href*='wa.me']");
        if (!a) {
            return;
        }
        let text = "";
        try {
            text = new URL(a.href).searchParams.get("text") || "";
        } catch (e) {
            text = "";
        }
        logWhatsapp(a.dataset.log, text);
    });
}

function init() {
    const root = document.querySelector(".o_ins_team");
    if (!root) {
        return;
    }
    setupNavigation(root);
    setupMessages(root);
    setupWhatsappLog(root);
    // el menú «Llamar a la aseguradora» se cierra al tocar fuera
    document.addEventListener("click", (ev) => {
        root.querySelectorAll("details.o_it_call[open]").forEach((d) => {
            if (!d.contains(ev.target)) {
                d.removeAttribute("open");
            }
        });
    });
    // Marcador «Vive Seguro · recibos»: el enlace javascript: se arma aquí (el servidor no lo imprime)
    root.querySelectorAll("a[data-bookmarklet]").forEach((a) => {
        a.setAttribute("href", a.dataset.bookmarklet);
        a.addEventListener("click", (ev) => {
            ev.preventDefault();
            a.classList.add("o_it_shake");
            const tip = a.parentElement.querySelector(".o_it_bm_tip");
            if (tip) {
                tip.hidden = false;
            }
        });
    });
    root.querySelectorAll(".o_it_board[data-block]").forEach(setupBoard);
    root.querySelectorAll(".o_it_policy_search").forEach(setupPolicySearch);
    root.querySelectorAll(".o_it_combo").forEach(setupCombo);
    root.querySelectorAll(".o_it_mic").forEach(setupMic);
    root.querySelectorAll("input[type='file'][multiple]").forEach(setupFilePicker);
    // Formularios que piden confirmación (p. ej. eliminar un prospecto)
    root.querySelectorAll("form[data-confirm]").forEach((form) =>
        form.addEventListener("submit", (ev) => {
            if (!window.confirm(form.dataset.confirm)) {
                ev.preventDefault();
            }
        })
    );
    root.querySelectorAll("form").forEach((form) => {
        setupOffers(form);
        setupRequirements(form);
    });
    // Carátula: se sube en cuanto eligen el archivo
    root.querySelectorAll(".o_it_autosubmit").forEach((input) =>
        input.addEventListener("change", () => {
            if (input.files.length) {
                toast("Leyendo la carátula…");
                input.form.submit();
            }
        })
    );
    // Muestra el nombre de los archivos elegidos en las notas
    root.querySelectorAll(".o_it_file").forEach((input) =>
        input.addEventListener("change", () => {
            const names = input.closest("form").querySelector(".o_it_file_names");
            if (names) {
                names.textContent = [...input.files].map((f) => f.name).join(", ");
            }
        })
    );
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
} else {
    init();
}
