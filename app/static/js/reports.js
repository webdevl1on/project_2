/* Report settings live only on the current page. security_session.js supplies CSRF. */
(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const endpoint = "/admin/reports";
    const pageError = byId("report-error");

    async function post(path, body) {
        const response = await fetch(endpoint + path, {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify(body), cache: "no-store"
        });
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Перевірте дані.");
        return data;
    }

    async function save(button, error, path, body, redirect) {
        error.hidden = true;
        button.disabled = true;
        try {
            const result = await post(path, body);
            if (redirect) location.assign(endpoint + "/officials?key=" + result.id);
            else location.reload();
        } catch (cause) {
            button.disabled = false;
            error.textContent = cause.message;
            error.hidden = false;
            error.scrollIntoView({block: "nearest"});
        }
    }

    function reference(value) {
        const [source, id] = value.split(":");
        return {source, id: Number(id)};
    }

    function filter(input, rows, empty) {
        input.addEventListener("input", () => {
            const term = input.value.trim().toLocaleLowerCase("uk");
            let matches = 0;
            for (const row of rows) {
                row.hidden = !row.textContent.toLocaleLowerCase("uk").includes(term);
                if (!row.hidden) matches++;
            }
            if (empty) empty.hidden = matches > 0;
            else byId("performer").value = "";
        });
    }

    function layouts() {
        const layout = byId("layout-dialog");
        const acting = byId("acting-dialog");
        const titles = {create: "Новий макет", rename: "Перейменувати макет", copy: "Копіювати макет"};
        filter(byId("member-filter"), acting.querySelectorAll("#performer optgroup option"));
        layout.addEventListener("show.bs.modal", event => {
            const action = event.relatedTarget.dataset.action;
            const row = event.relatedTarget.closest("tr");
            const form = layout.querySelector("form");
            form.reset();
            layout.querySelector("[role=alert]").hidden = true;
            byId("layout-title").textContent = titles[action];
            form.querySelector("[data-starter]").hidden = action !== "create";
            form.elements.office.disabled = action !== "create";
            if (row) byId("layout-name").value = row.querySelector("th").textContent + (action === "copy" ? " (копія)" : "");
            form.onsubmit = e => {
                e.preventDefault();
                const body = {name: byId("layout-name").value};
                if (row) body.revision = Number(row.dataset.revision);
                else body.office = reference(form.elements.office.value);
                const path = row ? "/layouts/" + row.dataset.layout + "/" + action : "/layouts";
                save(e.submitter, form.querySelector("[role=alert]"), path, body);
            };
        });

        acting.addEventListener("show.bs.modal", event => {
            const row = event.relatedTarget.closest("tr");
            const form = acting.querySelector("form");
            form.reset();
            byId("member-filter").dispatchEvent(new Event("input"));
            form.querySelector("[role=alert]").hidden = true;
            byId("acting-title").textContent = row ? "Замінити Т.в.о." : "Вказати Т.в.о.";
            form.elements.office.disabled = Boolean(row);
            if (row) form.elements.office.value = row.dataset.office;
            form.onsubmit = e => {
                e.preventDefault();
                const body = {office: reference(form.elements.office.value), performer: reference(form.elements.performer.value)};
                if (row) body.expected = Number(row.dataset.appointment);
                save(e.submitter, form.querySelector("[role=alert]"), "/acting", body);
            };
        });

        for (const button of document.querySelectorAll("[data-disable]")) {
            button.onclick = () => {
                const row = button.closest("tr").dataset;
                if (confirm("Вимкнути цей макет? Він зникне зі списку активних."))
                    save(button, pageError, "/layouts/" + row.layout + "/disable", {revision: Number(row.revision)});
            };
        }
        for (const button of document.querySelectorAll("[data-end]")) {
            button.onclick = () => {
                const row = button.closest("tr").dataset;
                if (confirm("Повернути штатного адресата в усіх рапортах?"))
                    save(button, pageError, "/acting/" + row.appointment + "/end", {office: reference(row.office)});
            };
        }
    }

    function directory(form) {
        filter(byId("office-filter"), document.querySelectorAll("[data-official]"), byId("no-officials"));
        const preview = byId("official-preview");
        const fields = form.querySelectorAll("[data-form]");
        const data = () => ({...Object.fromEntries(new FormData(form)), is_active: form.elements.is_active.checked});
        let timer, sequence = 0;
        function refresh(event) {
            const request = ++sequence;
            clearTimeout(timer);
            const changed = event?.target;
            byId("holder").disabled = byId("vacant").checked;
            for (const field of fields) {
                const [part] = field.dataset.form.split(":");
                if (changed === byId("sex") || changed === byId(part)) field.value = "";
                field.placeholder = byId(part).labels[0].textContent;
            }
            preview.textContent = "Заповніть посаду й дані особи.";
            if (!form.checkValidity()) return;
            preview.textContent = "Оновлення…";
            timer = setTimeout(async () => {
                try {
                    const result = await post("/officials/preview", data());
                    if (request !== sequence) return;
                    preview.textContent = result.lines.join("\n");
                    for (const field of fields) {
                        const hint = result.forms[field.dataset.form];
                        if (hint) field.placeholder = hint;
                    }
                } catch (error) {
                    if (request === sequence) preview.textContent = error.message;
                }
            }, 250);
        }
        form.addEventListener("input", refresh);
        form.onsubmit = event => {
            event.preventDefault();
            save(event.submitter, pageError, "/officials", data(), true);
        };
        refresh();
    }

    if (byId("official")) directory(byId("official"));
    else layouts();
})();
