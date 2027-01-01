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
        byId("mode").disabled = busy || dirty;
        if (dirty) groups();
        byId("definition").inert = busy;
        byId("all-inputs").inert = busy;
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
        definition = data.definition;
        separate = [];
        sessions.clear();
        byId("all-inputs").open = false;
        byId("person-form").reset();
        byId("param-form").reset();
        byId("source").value = "manual";
        byId("param-type").value = "text";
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
            if (choice?.parameter) {
                const param = definition.parameters[choice.parameter];
                summary = param.label + " · " + catalog.types[param.type];
            } else if (choice) {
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
            if (definition.sections?.[row.id]) {
                const label = {body:"Тіло",address:"Адресат",signature:"Підписант"}[definition.sections[row.id]];
                summary = label + " · " + summary;
            }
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
    let definition, editingPerson, editingParam, groupRevision = 0;
    const bindings = () => Object.fromEntries(rows.filter(r => r.choice).map(r => [r.id,r.choice]));
    options("source", Object.entries(catalog.sources), "manual");
    options("param-type", Object.entries(catalog.types), "text");
    byId("source").selectedOptions[0].defaultSelected = true;
    byId("param-type").selectedOptions[0].defaultSelected = true;
    let separate = [], sessions = new Map();
    const baseRole = role => role.replace(/^!/, "");
    const staff = async body => (await request("staff", new Blob([JSON.stringify(body)], {type:"application/json"}))).json();
    function profileFields(role) {
        return catalog.profile_fields.filter(code => rows.some(row => {
            if (row.choice?.role !== baseRole(role) || row.choice.field !== code) return false;
            const split = separate.includes(row.choice.role) && definition.sections?.[row.id] === "signature";
            return split === role.startsWith("!");
        }));
    }
    function clearRole(role) {
        sessions.delete(role);
        sessions.delete("!" + role);
        separate = separate.filter(item => item !== role);
        forget("!" + role + ":");
    }
    async function configureOffice(saved) {
        const enabled = byId("source").value === "staff";
        byId("directory-note").hidden = byId("source").value !== "directory";
        byId("office-settings").hidden = !enabled;
        byId("candidate-settings").hidden = true;
        byId("candidate-list").replaceChildren();
        options("office", [["","Без фіксованої посади · пошук"]]);
        if (!enabled) return;
        const positions = await staff({positions_only:true});
        const select = byId("office");
        for (const p of positions) select.add(new Option(p.label,p.id));
        if (!saved) return;
        select.value = saved.target;
        if (!select.value) {
            select.selectedIndex = 0;
            return message("Збережена посада недоступна. Виберіть чинну посаду.");
        }
        await candidates(saved.candidates);
    }
    async function candidates(saved = []) {
        const target = Number(byId("office").value);
        const list = byId("candidate-list");
        list.replaceChildren();
        byId("candidate-search").value = "";
        byId("candidate-settings").hidden = !target;
        if (!target) return;
        const positions = await staff({positions_only:true,target});
        for (const p of positions) {
            if (p.id === target) continue;
            const label = element("label","");
            const check = document.createElement("input");
            check.type = "checkbox";
            check.value = p.id;
            check.checked = saved.includes(p.id);
            label.append(check," " + p.label);
            list.append(label);
        }
        if (saved.length !== list.querySelectorAll(":checked").length)
            message("Частина збережених посад недоступна. Перед збереженням перевірте список ТВО.");
        if (!list.childElementCount) list.textContent = "Інших чинних посад немає.";
    }
    byId("candidate-search").oninput = event => {
        for (const label of byId("candidate-list").children)
            label.hidden = !label.textContent.toLowerCase().includes(event.target.value.toLowerCase());
    };
    byId("source").onchange = () => run(() => configureOffice());
    byId("office").onchange = () => run(() => candidates());
    function button(text, action) {
        const node = element("button",text);
        node.type = "button";
        node.className = "btn btn-sm btn-outline-primary";
        node.onclick = action;
        return node;
    }
    function replaceStaff(role, data, acting) {
        const prefix = role + ":";
        for (const key of Object.keys(values)) {
            if (key.startsWith(prefix) && !/^(text:|date$)/.test(key.slice(prefix.length))) delete values[key];
        }
        for (const [key,value] of Object.entries(data.values)) values[prefix+key] = value;
        sessions.set(role,{...data,acting});
        draft = {...values};
    }
    function staffPanel(section, role) {
        const name = baseRole(role);
        const state = sessions.get(role);
        const saved = definition.offices?.[name] || {};
        const office = state?.office || saved;
        const box = element("div","");
        box.className = "dg-staff";
        section.append(box);
        const load = (acting,person,chosen = office) => run(async () => {
            const data = await staff({...chosen,acting,person,fields:profileFields(role)});
            replaceStaff(role,{...data,office:chosen},acting);
            edit(selected);
        });
        if (office.target || rows.some(r=>r.choice?.role===name && definition.sections?.[r.id]==="address")) {
            const picker = button("Вибрати посаду для цього документа",()=>run(async () => {
                const positions = await staff({positions_only:true});
                const select = document.createElement("select");
                select.className = "form-select";
                select.setAttribute("aria-label","Посада для цього документа");
                select.add(new Option("Виберіть посаду",""));
                for (const p of positions) select.add(new Option(p.label,p.id));
                select.value = office.target || "";
                select.onchange = () => {
                    const target = Number(select.value);
                    if (target) load(false,undefined,target === saved.target ? saved : {target});
                };
                picker.replaceWith(select);
            }));
            box.append(picker);
        }
        if (office.target) {
            if (state?.values["position:nominative"]) box.append(element("strong",state.values["position:nominative"]));
            const label = element("label","");
            const acting = document.createElement("input");
            acting.type = "checkbox";
            acting.checked = !!state?.acting;
            acting.onchange = () => {
                const next = acting.checked;
                acting.checked = !next;
                load(next);
            };
            label.append(acting," Т.в.о.");
            box.append(label,button("Відновити штатні дані",()=>load(false)));
            if (state?.unavailable) box.append(element("small","Деякі посади недоступні. Перевірте налаштування учасника."));
            if (state && !state.selected && !state.acting)
                box.append(element("small","Немає однозначного призначення. Скористайтеся пошуком або введіть дані вручну."));
        }
        function results(items) {
            const list = element("div","");
            list.className = "dg-results";
            for (const item of items) list.append(button(item.label,()=>load(!!state?.acting,item.id)));
            return list;
        }
        if (state?.acting) {
            box.append(element("strong","Кандидати на ТВО"),results(state.recommended));
            if (!state.recommended.length) box.append(element("small","За вибраними посадами кандидатів немає."));
        }
        const input = document.createElement("input");
        input.placeholder = "Пошук за ПІБ або посадою";
        input.maxLength = 120;
        input.className = "form-control";
        const found = element("div","");
        const search = () => run(async () => {
            const data = await staff({...office,query:input.value.trim(),acting:!!state?.acting});
            found.replaceChildren(data.matches.length ? results(data.matches) : "Збігів немає. Введіть дані нижче.");
        });
        input.onkeydown = e => { if (e.key==="Enter") search(); };
        box.append(input,button("Знайти",search),found,button("Ввести вручну",()=>{
            const data = {...state,selected:false,warnings:{},values:{},recommended:state?.recommended || []};
            for (const [key,value] of Object.entries(state?.values || {}))
                if (office.target && /^(position:|unit$|short$)/.test(key)) data.values[key] = value;
            replaceStaff(role,data,!!state?.acting);
            edit(selected);
        }));
        for (const [code,warning] of Object.entries(state?.warnings || {})) {
            if (profileFields(role).includes(code))
                box.append(element("small",warning === "Доступ обмежено" ? catalog.fields[code].label + " · " + warning : warning));
        }
        if (state?.values["name:nominative"])
            box.append(element("small",[state.values["rank:nominative"],state.values["name:nominative"],state.values["surname:nominative"]].filter(Boolean).join(" ")));
    }
    function signerPanel(section,role) {
        if (role.startsWith("!")) return;
        const parts = rows.filter(r=>r.choice?.role===role).map(r=>definition.sections?.[r.id] || "body");
        if (!parts.includes("signature") || !parts.some(part=>part!=="signature")) return;
        const label = element("label","");
        const check = document.createElement("input");
        check.type = "checkbox";
        check.checked = separate.includes(role);
        check.onchange = () => {
            if (check.checked) {
                separate.push(role);
                for (const [key,value] of Object.entries(values))
                    if (key.startsWith(role+":")) values["!"+key] = value;
                if (sessions.has(role)) sessions.set("!"+role,sessions.get(role));
            } else {
                separate = separate.filter(item=>item!==role);
                sessions.delete("!"+role);
                forget("!"+role+":");
            }
            edit(selected);
        };
        label.append(check," Вибрати підписанта окремо");
        section.append(label);
    }
    function entry(parent, label, used, change, remove) {
        const line = document.createElement("div");
        line.className = "dg-entry";
        const modify = element("button","Змінити");
        const drop = element("button","Вилучити");
        modify.className = "btn btn-sm btn-outline-secondary";
        drop.className = "btn btn-sm btn-outline-danger";
        modify.onclick = change;
        drop.disabled = used;
        if (used) drop.title = "Спочатку перепризначте пов’язані поля";
        drop.onclick = () => {
            if (dirty) return message("Спочатку застосуйте або скасуйте зміни поточного поля.");
            remove();
        };
        line.append(element("span", label), modify, drop);
        byId(parent).append(line);
    }
    function showDefinition() {
        byId("people").replaceChildren();
        byId("params").replaceChildren();
        for (const [name,source] of Object.entries(definition.participants)) {
            entry("people", name + " · " + catalog.sources[source], rows.some(r => r.choice?.role === name), () => {
                editingPerson = name;
                run(() => configureOffice(definition.offices?.[name]));
                byId("person-name").value = name;
                byId("source").value = source;
                byId("save-person").textContent = "Зберегти учасника";
                byId("person-name").focus();
            }, () => {
                if (!dirty) {
                    delete definition.participants[name];
                    if (definition.offices) delete definition.offices[name];
                    clearRole(name);
                    forget(name + ":");
                    byId("person-form").reset();
                    edit(selected);
                }
            });
        }
        for (const [key,p] of Object.entries(definition.parameters)) {
            const used = rows.some(r => r.choice?.parameter === key);
            entry("params", p.label + " · " + catalog.types[p.type] + (p.required ? " *" : ""), used, () => {
                editingParam = key;
                byId("param-name").value = p.label;
                byId("param-type").value = p.type;
                byId("param-type").disabled = used;
                byId("variants-wrap").hidden = p.type !== "list";
                byId("variants").value = p.options.join("\n");
                byId("required").checked = p.required;
                byId("save-param").textContent = "Зберегти параметр";
                byId("param-name").focus();
            }, () => {
                if (!dirty) {
                    delete definition.parameters[key];
                    delete values["@" + key];
                    byId("param-form").reset();
                    edit(selected);
                }
            });
        }
    }
    function forget(prefix, replacement) {
        for (const key of Object.keys(values)) {
            if (!key.startsWith(prefix)) continue;
            if (replacement) values[replacement + key.slice(prefix.length)] = values[key];
            delete values[key];
        }
    }
    byId("param-type").onchange = () => {
        byId("variants-wrap").hidden = byId("param-type").value !== "list";
    };
    byId("param-form").onreset = () => {
        editingParam = null;
        byId("param-type").disabled = false;
        byId("variants-wrap").hidden = true;
        byId("save-param").textContent = "Додати параметр";
    };
    byId("person-form").onreset = () => {
        editingPerson = null;
        byId("office-settings").hidden = byId("directory-note").hidden = true;
        byId("office").replaceChildren();
        byId("save-person").textContent = "Додати учасника";
    };
    function saveDefinition(next, apply) {
        if (dirty) return message("Спочатку застосуйте або скасуйте зміни поточного поля.");
        run(async () => {
            await request("inputs",JSON.stringify({definition:next,choices:{},demo:demo()}));
            definition = next;
            apply();
            edit(selected);
        });
    }
    byId("person-form").onsubmit = event => {
        event.preventDefault();
        const name = byId("person-name").value.trim();
        const old = editingPerson;
        const next = structuredClone(definition);
        if (old) delete next.participants[old];
        if (Object.keys(next.participants).some(key => key.toLowerCase() === name.toLowerCase()))
            return message("Учасник із такою назвою вже існує.");
        next.participants = {...next.participants,[name]:byId("source").value};
        if (next.offices && old) delete next.offices[old];
        const target = Number(byId("office").value);
        if (target && next.participants[name] === "staff") {
            next.offices ??= {};
            next.offices[name] = {target, candidates:Array.from(
                byId("candidate-list").querySelectorAll(":checked"), input => Number(input.value))};
        }
        const changedOffice = old && (definition.participants[old] !== next.participants[name] ||
            definition.offices?.[old]?.target !== next.offices?.[name]?.target);
        saveDefinition(next, () => {
            if (old) clearRole(old);
            if (changedOffice) forget(old+":");
            if (old && old !== name) {
                for (const row of rows) if (row.choice?.role === old) row.choice.role = name;
                forget(old + ":", name + ":");
            }
            byId("person-form").reset();
        });
    };
    byId("param-form").onsubmit = event => {
        event.preventDefault();
        const next = structuredClone(definition);
        const key = editingParam || "p" + crypto.randomUUID().replaceAll("-", "");
        const type = byId("param-type").value;
        const spec = {label:byId("param-name").value.trim(), type, required:byId("required").checked,
            options:type === "list" ? byId("variants").value.split("\n").map(s => s.trim()).filter(Boolean) : []};
        next.parameters[key] = spec;
        saveDefinition(next, () => {
            if (type === "list" && !spec.options.includes(values["@"+key])) delete values["@"+key];
            byId("param-form").reset();
        });
    };
    function bindingMode() {
        const key = byId("binding").value;
        const param = definition.parameters[key];
        byId("participant-fields").hidden = !!param;
        byId("custom-wrap").hidden = !!param || !!byId("role").value;
        byId("param-format-wrap").hidden = param?.type !== "date";
        if (param) {
            for (const id of ["format-wrap","case-wrap","register-wrap"]) byId(id).hidden = true;
        } else formats(selection());
    }
    function inputFor(source, state, onInput) {
        const label = element("label",source.label + (source.required ? " *" : ""));
        const kind = source.type || source.part;
        const input = document.createElement(kind === "list" ? "select" :
            ["multiline","text"].includes(kind) && source.type !== "text" ? "textarea" : "input");
        if (kind === "list") {
            input.add(new Option("Виберіть значення",""));
            for (const item of source.options) input.add(new Option(item,item));
        } else {
            if (kind === "date") input.type = "date";
            if (kind === "integer") input.inputMode = "numeric";
            input.maxLength = 4000;
        }
        input.className = kind === "list" ? "form-select" : "form-control";
        input.autocomplete = "off";
        if (!demo() && !source.type && kind !== "date" && kind !== "text")
            input.placeholder = "Заповніть вручну";
        input.dataset.key = source.key;
        input.value = state[source.key] ?? (demo() ? source.example : "");
        input.oninput = () => onInput(input.value);
        label.append(input);
        return label;
    }
    async function groups() {
        const id = ++groupRevision;
        const panel = byId("groups");
        panel.replaceChildren();
        if (!byId("all-inputs").open) return;
        if (dirty) {
            panel.textContent = "Застосуйте або скасуйте зміни поточного поля.";
            return;
        }
        try {
            const data = await (await request("inputs",JSON.stringify({definition,separate,choices:bindings(),demo:demo()}))).json();
            if (id !== groupRevision) return;
            const sections = new Map();
            for (const source of data) {
                if (!sections.has(source.role)) {
                    const section = document.createElement("section");
                    const name = source.role && baseRole(source.role);
                    const title = source.role?.startsWith("!") ? "Підписант · " + name : name;
                    section.append(element("h3",title || "Параметри документа"));
                    if (name && !demo()) {
                        signerPanel(section,source.role);
                        if (definition.participants[name] === "staff") staffPanel(section,source.role);
                        if (definition.participants[name] === "directory")
                            section.append(element("small","Військова частина · заповніть вручну"));
                    }
                    sections.set(source.role,section);
                    panel.append(section);
                }
                if (source.part === "text" && !source.type) {
                    const row = rows.findIndex(item => source.key === source.role + ":text:" + item.id);
                    source.label += " · №" + (row + 1);
                }
                sections.get(source.role).append(inputFor(source,values,value => {
                    values[source.key] = draft[source.key] = value;
                    if (selected.supported) preview(true);
                }));
            }
            if (!data.length) panel.textContent = "Спочатку призначте поля документа.";
        } catch (error) { if (id === groupRevision) message(error.message); }
    }
    byId("all-inputs").ontoggle = groups;
    function edit(row) {
        message();
        selected = row;
        revision++;
        dirty = false;
        draft = {...values};
        byId("section").value = definition.sections?.[row.id] || "body";
        byId("heading").textContent = "Налаштування поля №" + (rows.indexOf(row) + 1);
        byId("warning").textContent = row.warning;
        byId("settings").hidden = !row.supported;
        list();
        updateButtons();
        showDefinition();
        groups();
        if (!row.supported) return;
        roles = new Set([...Object.keys(definition.participants),...catalog.roles]);
        const initial = row.choice || {role: catalog.roles[0], field: "full_name"};
        options("role", [...Array.from(roles, role => [role, role]), ["", "+ Інший учасник"]], initial.role);
        byId("custom-wrap").hidden = true;
        byId("custom").value = "";
        options("field", Object.entries(catalog.fields).map(([key, item]) => [key, item.label]), initial.field);
        formats(initial);
        options("binding", [["","Дані учасника"],...Object.entries(definition.parameters).map(([key,p])=>[key,"Параметр · " + p.label])],initial.parameter);
        byId("param-format").value = initial.format === "words" ? "words" : "digits";
        if (initial.parameter) bindingMode();
        byId("inputs").open = !demo() || initial.field === "text";
        preview(true);
    }
    function selection() {
        const key = byId("binding").value;
        if (key) return {parameter:key, format:definition.parameters[key].type === "date" ? byId("param-format").value : "plain"};
        return {role: byId("role").value || byId("custom").value.trim(),
            field: byId("field").value, format: byId("format").value,
            case: byId("case").value, register: byId("register").value};
    }
    function showSources(sources) {
        const pane = byId("sources");
        pane.replaceChildren();
        for (const source of sources) {
            const label = inputFor(source,draft,value => {
                draft[source.key] = value;
                dirty = true;
                updateButtons();
                preview(false);
            });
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
                const body = JSON.stringify({definition,separate,slot:selected.id,choice:selection(),values:draft,demo:demo()});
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
        const choices = bindings();
        body.append("file", file);
        body.append("settings", JSON.stringify({definition,choices,separate:action === "test" ? separate : [], values: action === "test" ? values : {}, demo:demo()}));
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
        if (demo() && sessions.size) {
            if (!confirm("Очистити дані учасників зі штату й повернутися до прикладів?")) {
                byId("mode").value = "manual";
                return;
            }
            for (const role of sessions.keys()) forget(role+":");
            sessions.clear();
            separate = [];
            edit(selected);
            return;
        }
        if (!demo() && !dirty) {
            byId("all-inputs").open = true;
            return run(async () => {
                try {
                    const failures = [];
                    for (const [role,office] of Object.entries(definition.offices || {})) {
                        if (sessions.has(role) || !rows.some(r=>r.choice?.role === role)) continue;
                        let data;
                        try { data = await staff({...office,fields:profileFields(role)}); }
                        catch (error) { failures.push(role + " · " + error.message); continue; }
                        const edits = {...values};
                        replaceStaff(role,data,false);
                        Object.assign(values,edits);
                    }
                    if (failures.length) throw new Error(failures.join(" "));
                } finally { edit(selected); }
            });
        }
        groups();
        if (!selected.supported) return;
        if (!demo()) byId("inputs").open = true;
        preview(true);
    };
    for (const id of ["section","binding","param-format","field","format","role","case","register","custom"]) {
        byId(id).oninput = () => {
            dirty = true;
            if (id === "binding") bindingMode();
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
        definition.sections ??= {};
        definition.sections[selected.id] = byId("section").value;
        selected.warning = "";
        const name = selected.choice.role;
        if (name && !Object.hasOwn(definition.participants,name))
            definition.participants = {...definition.participants,[name]:"manual"};
        values = draft;
        edit(selected);
    };
    for (const action of ["test","template"]) byId(action).onclick = () => run(() => download(action));
})();
