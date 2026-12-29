(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const catalog = JSON.parse(byId("designer-options").textContent);
    const url = "/admin/document-designer/";
    let file, rows = [], selected, roles, values = {}, draft = {};
    let dirty = false, busy = false, revision = 0, timer;
    const demo = () => byId("mode").value === "demo";
    const element = (name, text) => {
        const node = document.createElement(name);
        node.textContent = text;
        return node;
    };
    function message(text = "") {
        byId("message").hidden = !text;
        byId("message").textContent = text;
        if (text) byId("message").scrollIntoView({block: "nearest"});
    }
    function updateButtons() {
        const count = rows.filter(row => row.choice).length;
        byId("progress").textContent = "Призначено " + count + " з " + rows.length +
            (dirty ? " · Застосуйте зміни перед завантаженням" : "");
        for (const name of ["test", "template"]) byId(name).disabled = busy || dirty || !count;
        for (const name of ["sample", "choose", "mode", "controls"]) byId(name).disabled = busy;
        byId("loading").hidden = !busy;
    }
    async function request(action, body) {
        const response = await fetch(url + action, body ? {method: "POST", body} : {});
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(typeof data.detail === "string" ? data.detail : "Не вдалося опрацювати запит.");
        }
        return response;
    }
    async function run(task) {
        if (busy) return;
        busy = true;
        message();
        updateButtons();
        try { await task(); }
        catch (error) { message(error.message); }
        finally { busy = false; updateButtons(); }
    }
    const confirmChange = () => !dirty || confirm("Відкинути незастосовані зміни поля?");
    async function openFile(input) {
        if (!confirmChange()) return;
        if (!input) input = new File([await (await request("example")).blob()], "Приклад.docx");
        if (input.size > 10 * 1024 * 1024) throw new Error("Виберіть DOCX до 10 МіБ.");
        const body = new FormData();
        body.append("file", input);
        const data = await (await request("inspect", body)).json();
        if (!data.slots.length) throw new Error("У документі немає полів Word. Додайте елементи керування на вкладці «Розробник».");
        file = input;
        rows = data.slots;
        roles = new Set(catalog.roles);
        for (const row of rows) if (row.choice) roles.add(row.choice.role);
        values = {};
        byId("mode").value = "demo";
        byId("filename").textContent = input.name;
        byId("intro").hidden = true;
        byId("studio").hidden = false;
        byId("search").value = "";
        edit(rows.find(row => row.supported) || rows[0]);
    }
    function list() {
        const panel = byId("slots");
        const scroll = panel.scrollTop;
        panel.replaceChildren();
        const query = byId("search").value.trim().toLocaleLowerCase("uk");
        rows.forEach((row, index) => {
            const choice = row.choice;
            let summary = row.tag;
            if (choice) {
                const field = catalog.fields[choice.field];
                summary = [choice.role, field.label, field.formats[choice.format].label,
                    catalog.cases[choice.case], choice.register !== "keep" && catalog.registers[choice.register]]
                    .filter(Boolean).join(" · ");
            }
            if (![row.location, row.before, row.text, row.after, summary].join(" ").toLocaleLowerCase("uk").includes(query)) return;
            const button = document.createElement("button");
            button.setAttribute("aria-pressed", String(row === selected));
            const title = element("small", row.location + " · №" + (index + 1));
            title.append(element(choice ? "strong" : "em", choice ? "Призначено" :
                row.supported ? "Без призначення" : "Не підтримується"));
            button.append(title, row.before, element("mark", row.text || "Порожнє поле"), row.after);
            if (summary) {
                const line = element("span", summary);
                line.className = "dg-summary";
                button.append(line);
            }
            button.onclick = () => {
                if (!busy && row !== selected && confirmChange()) {
                    edit(row);
                    if (matchMedia("(max-width:850px)").matches) byId("editor").scrollIntoView({block:"nearest"});
                }
            };
            panel.append(button);
        });
        if (!panel.childElementCount) panel.append(element("p", "За цим запитом полів немає."));
        panel.scrollTop = scroll;
    }
    function options(id, entries, value) {
        const select = byId(id);
        select.replaceChildren(...entries.map(([key, label]) => new Option(label, key)));
        if (entries.some(([key]) => key === value)) select.value = value;
        const wrap = byId(id + "-wrap");
        if (wrap) wrap.hidden = entries.length < 2;
    }
    function formats(choice = {}) {
        const field = catalog.fields[byId("field").value];
        options("format", Object.entries(field.formats).map(([key, item]) => [key,item.label]),
            choice.format || (field.formats.full ? "full" : undefined));
        variants(choice);
    }
    function variants(choice) {
        const format = catalog.fields[byId("field").value].formats[byId("format").value];
        options("case", format.cases.map(key => [key, catalog.cases[key]]), choice.case);
        options("register", format.registers.map(key => [key, catalog.registers[key]]), choice.register);
    }
    function edit(row) {
        message();
        selected = row;
        revision++;
        dirty = false;
        draft = {...values};
        byId("heading").textContent = "Налаштування поля №" + (rows.indexOf(row) + 1);
        byId("warning").textContent = row.warning;
        byId("settings").hidden = !row.supported;
        list();
        updateButtons();
        if (!row.supported) return;
        const initial = row.choice || {role: catalog.roles[0], field: "full_name"};
        options("role", [...Array.from(roles, role => [role, role]), ["", "+ Інший учасник"]], initial.role);
        byId("custom-wrap").hidden = true;
        byId("custom").value = "";
        options("field", Object.entries(catalog.fields).map(([key, item]) => [key, item.label]), initial.field);
        formats(initial);
        byId("inputs").open = !demo() || initial.field === "text";
        preview(true);
    }
    function selection() {
        return {role: byId("role").value || byId("custom").value.trim(),
            field: byId("field").value, format: byId("format").value,
            case: byId("case").value, register: byId("register").value};
    }
    function showSources(sources) {
        const pane = byId("sources");
        pane.replaceChildren();
        for (const source of sources) {
            const label = element("label", source.label);
            const input = document.createElement(source.part === "text" ? "textarea" : "input");
            if (source.part === "date") input.type = "date";
            input.className = "form-control";
            input.maxLength = 4000;
            input.dataset.key = source.key;
            input.value = draft[source.key] ?? (demo() ? source.example : "");
            input.oninput = () => {
                draft[source.key] = input.value;
                dirty = true;
                updateButtons();
                preview(false);
            };
            label.append(input);
            pane.append(label);
        }
    }
    function preview(refresh) {
        const seq = ++revision;
        clearTimeout(timer);
        byId("preview").textContent = "…";
        byId("apply").disabled = true;
        if (refresh) byId("sources").replaceChildren();
        timer = setTimeout(async () => {
            try {
                const body = JSON.stringify({slot:selected.id,choice:selection(),values:draft,demo:demo()});
                const data = await (await request("preview", body)).json();
                if (seq !== revision) return;
                if (refresh) showSources(data.sources);
                byId("preview").textContent = data.error || data.value || "Порожній рядок";
                byId("preview").dataset.error = String(Boolean(data.error));
                byId("apply").disabled = false; // A template can be configured before entering data.
            } catch (error) {
                if (seq !== revision) return;
                byId("preview").textContent = error.message;
                byId("preview").dataset.error = "true";
            }
        }, 120);
    }
    async function download(action) {
        const body = new FormData();
        const choices = Object.fromEntries(rows.filter(row => row.choice).map(row => [row.id, row.choice]));
        body.append("file", file);
        body.append("settings", JSON.stringify({choices, values: action === "test" ? values : {}, demo:demo()}));
        const response = await request(action, body);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(await response.blob());
        link.download = file.name.replace(/\.docx$/i, "") + (action === "test" ? "-тест.docx" : "-шаблон.docx");
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    }
    byId("choose").onclick = () => byId("upload").click();
    byId("upload").onchange = event => {
        const file = event.target.files[0];
        event.target.value = "";
        if (file) run(() => openFile(file));
    };
    byId("sample").onclick = () => run(() => openFile());
    byId("search").oninput = list;
    byId("mode").onchange = () => {
        if (!demo()) byId("inputs").open = true;
        preview(true);
    };
    for (const id of ["field","format","role","case","register","custom"]) {
        byId(id).oninput = () => {
            dirty = true;
            if (id === "field") formats();
            if (id === "format") variants(selection());
            if (id === "role") byId("custom-wrap").hidden = Boolean(byId("role").value);
            if (byId("field").value === "text") byId("inputs").open = true;
            updateButtons();
            preview(true);
        };
    }
    byId("restore").onclick = () => {
        for (const input of byId("sources").querySelectorAll("[data-key]")) delete draft[input.dataset.key];
        dirty = true;
        updateButtons();
        preview(true);
    };
    byId("cancel").onclick = () => edit(selected);
    byId("settings").onsubmit = event => {
        event.preventDefault();
        if (byId("apply").disabled) return;
        selected.choice = selection();
        selected.warning = "";
        roles.add(selected.choice.role);
        values = draft;
        edit(selected);
    };
    for (const action of ["test","template"]) byId(action).onclick = () => run(() => download(action));
})();
