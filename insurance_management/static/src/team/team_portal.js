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

async function moveCard(board, card, column) {
    const target = board.querySelector(`.o_it_col[data-column="${column}"] .o_it_col_body`);
    const origin = card.parentElement;
    if (!target || target === origin) {
        return;
    }
    const next = card.nextSibling;
    target.prepend(card);
    refreshCounts(board);
    card.classList.add("o_it_saving");
    try {
        const result = await rpc("/equipo/api/mover", {
            block: board.dataset.block,
            record_id: Number(card.dataset.id),
            column,
        });
        if (!result.ok) {
            origin.insertBefore(card, next);
            refreshCounts(board);
            toast(result.error);
            return;
        }
        const select = card.querySelector(".o_it_move");
        if (select) {
            select.value = "";
            [...select.options].forEach((opt) => (opt.hidden = opt.value === column));
        }
        toast("Listo, se movió.");
    } catch {
        origin.insertBefore(card, next);
        refreshCounts(board);
        toast("Sin conexión: no se guardó. Intenta de nuevo.");
    } finally {
        card.classList.remove("o_it_saving");
    }
}

function setupBoard(board) {
    let dragged = null;
    board.addEventListener("dragstart", (ev) => {
        const card = ev.target.closest(".o_it_card[draggable='true']");
        if (!card) {
            return;
        }
        dragged = card;
        card.classList.add("o_it_dragging");
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", card.dataset.id);
    });
    board.addEventListener("dragend", () => {
        if (dragged) {
            dragged.classList.remove("o_it_dragging");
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
    });
    board.addEventListener("drop", (ev) => {
        const col = ev.target.closest(".o_it_col");
        if (!dragged || !col) {
            return;
        }
        ev.preventDefault();
        col.classList.remove("o_it_drop_target");
        moveCard(board, dragged, col.dataset.column);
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

function init() {
    const root = document.querySelector(".o_ins_team");
    if (!root) {
        return;
    }
    root.querySelectorAll(".o_it_board[data-block]").forEach(setupBoard);
    root.querySelectorAll(".o_it_policy_search").forEach(setupPolicySearch);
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
