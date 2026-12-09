/** @odoo-module **/
// Página de la Red: menú en celular y búsqueda en el directorio (sin dependencias).

function closeMenu(header) {
    header.classList.remove("is-open");
    const btn = header.querySelector(".rsi-burger");
    if (btn) btn.setAttribute("aria-expanded", "false");
}

document.addEventListener("click", (ev) => {
    const burger = ev.target.closest(".rsi-burger");
    if (burger) {
        const header = burger.closest(".rsi-header");
        const open = header.classList.toggle("is-open");
        burger.setAttribute("aria-expanded", open ? "true" : "false");
        return;
    }
    const navLink = ev.target.closest(".rsi-nav a");
    if (navLink) {
        closeMenu(navLink.closest(".rsi-header"));
    }
});

function normalize(text) {
    return (text || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").trim();
}

function filterDirectory(root) {
    const query = normalize(root.querySelector(".rsi-dir-search")?.value);
    const region = root.querySelector(".rsi-dir-region")?.value || "";
    let shown = 0;
    root.querySelectorAll(".rsi-acc").forEach((acc) => {
        const inRegion = !region || acc.dataset.region === region;
        let hits = 0;
        acc.querySelectorAll("li").forEach((li) => {
            const match = inRegion && (!query || normalize(li.dataset.search).includes(query));
            li.hidden = !match;
            if (match) hits++;
        });
        acc.hidden = hits === 0;
        if (query || region) {
            acc.open = hits > 0;
        }
        shown += hits;
    });
    const empty = root.querySelector(".rsi-dir__empty");
    if (empty) empty.hidden = shown > 0;
}

function onFilter(ev) {
    if (ev.target.matches(".rsi-dir-search, .rsi-dir-region")) {
        filterDirectory(ev.target.closest("#directorio"));
    }
}
document.addEventListener("input", onFilter);
document.addEventListener("change", onFilter);
