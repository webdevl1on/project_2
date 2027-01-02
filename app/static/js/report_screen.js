(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const config = JSON.parse(byId("rs-config").textContent);
    const S = ReportState, state = S.start(config), catalog = config.catalog;
    const preview = reportPreview(openBlock);
    const root = byId("rs-blocks"), message = byId("rs-message");
    const expanded = new Set(), cards = new Map();
    const base = "/admin/reports";
    const peopleCard = Symbol("people");
    let active, drag, timer, generation = 0, dirty = false, showErrors = false;
    let previewFailed = false;
    let lastPreview, saved = JSON.stringify(state.layout);

    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    }
    function button(text, fn, cls = "btn btn-sm btn-outline-primary", hint) {
        const node = el("button", cls, text);
        node.type = "button";
        if (hint) {
            node.title = hint;
            node.setAttribute("aria-label", hint);
        }
        node.onclick = fn;
        return node;
    }
    function select(label, options, value, change) {
        const node = el("select","form-select form-select-sm");
        node.setAttribute("aria-label", label);
        for (const [key, text] of options) node.add(new Option(text, key));
        node.value = value;
        node.onchange = () => change(node.value);
        return node;
    }
    function check(label, checked, change, group) {
        const wrap = el("label","rs-check"), input = el("input","form-check-input");
        input.type = group ? "radio" : "checkbox";
        if (group) input.name = group;
        input.checked = checked;
        input.onchange = () => change(input.checked);
        wrap.append(input, label);
        return wrap;
    }
    function input(label, value, change) {
        const node = el("input","form-control form-control-sm");
        node.autocomplete = "off";
        node.maxLength = 4000;
        node.setAttribute("aria-label", label);
        node.value = value;
        node.oninput = () => change(node.value);
        return node;
    }
    function labelled(label, control) {
        const node = el("label","rs-grow",label);
        node.append(control);
        return node;
    }
    function notice(text, failure = false) {
        previewFailed = false;
        message.hidden = !text;
        message.classList.toggle("rs-failure", failure);
        message.replaceChildren(text);
    }
    function fail(error) { notice(error.message, true); }
    async function post(path, body) {
        const response = await fetch(base + path, {
            method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify(body), cache:"no-store"
        });
        if (response.ok && path === "/word" && response.headers.has("Content-Disposition")) return response.blob();
        const result = await response.json();
        if (!response.ok) throw Error(response.status === 409
            ? "Запис змінився. Ваші зміни залишились на екрані. Перевірте актуальну редакцію в іншій вкладці."
            : typeof result.detail === "string" ? result.detail : "Не вдалося виконати дію.");
        return result;
    }

    function errors(items) {
        const list = byId("rs-errors");
        list.hidden = !items.length || !showErrors;
        list.replaceChildren(el("strong","","Заповніть поля для Word"));
        for (const item of items) {
            list.append(button(item.message, () => openBlock(item.block_id, item.slot), "rs-issue"));
        }
    }
    function schedule() {
        const ticket = ++generation;
        clearTimeout(timer);
        byId("rs-paper").setAttribute("aria-busy", "true");
        timer = setTimeout(async () => {
            try {
                const result = await post("/preview", S.payload(state));
                if (ticket !== generation) return;
                if (previewFailed) notice("");
                lastPreview = result;
                preview.draw(result.reports, active);
                hydrate(result);
                errors(result.errors);
            } catch (error) {
                if (ticket === generation) {
                    byId("rs-paper").replaceChildren();
                    fail(error);
                    previewFailed = true;
                }
            } finally {
                if (ticket === generation) byId("rs-paper").removeAttribute("aria-busy");
            }
        }, 240);
    }
    function draftChanged() {
        dirty = state.editing && JSON.stringify(state.layout) !== saved;
        schedule();
    }
    function correct(key, text) {
        if (text === undefined) state.corrections.delete(key);
        else state.corrections.set(key,text);
        for (const other of root.querySelectorAll("[data-manual]")) {
            if (other.dataset.manual === key && other !== document.activeElement) {
                other.value = text ?? "";
            }
        }
        draftChanged();
    }
    const bodyEditor = reportEditor({
        state,config,el,button,check,select,labelled,input,search,changed,draftChanged,correct,notice,
        highlight:preview.highlightField
    });
    function changed() {
        render();
        draftChanged();
    }
    function openBlock(id, slot) {
        preview.panel("editor");
        active = id;
        expanded.add(id);
        render();
        const card = cards.get(id);
        if (!card) return;
        card.node.scrollIntoView({block:"nearest"});
        const parts = card.parts || [];
        const index = parts.findIndex(part => part.slot === slot);
        preview.highlight(id);
        if (index >= 0 && card.selectField) return card.selectField(index);
        const field = index < 0 ? null : card.panel.querySelectorAll(".rs-field[data-enabled]")[index];
        if (field) field.scrollIntoView({block:"center"});
        const target = field?.querySelector("[data-manual], [data-source]");
        (target || card.titleInput || card.toggle).focus({preventScroll:true});
    }

    function search(label, choose, block) {
        const box = el("div"), results = el("div","rs-results");
        let sequence = 0, timeout;
        const query = input(label, "", text => {
            clearTimeout(timeout);
            const token = ++sequence;
            results.replaceChildren();
            timeout = setTimeout(() => find(text, token), 250);
        });
        query.type = "search";
        query.placeholder = "Пошук за ПІБ або посадою";
        query.maxLength = 120;
        results.setAttribute("aria-live","polite");
        async function find(text, token) {
            if (!text.trim() && !block) return;
            try {
                const data = await post("/search", {query:text, office:block?.office, candidates:block?.candidates});
                if (token !== sequence || !box.isConnected) return;
                const rows = text.trim() ? data.matches : data.recommended;
                results.replaceChildren();
                if (!text.trim()) results.append(el("strong","small","Рекомендовані особи"));
                if (!rows.length) results.append(el("div","rs-sub", text.trim() ? "Збігів немає." : "Для цього макета немає кандидатів. Скористайтеся пошуком."));
                for (const row of rows) results.append(button(row.label, () => choose(row), "rs-person"));
                if (data.unavailable) results.append(el("small","","Частина рекомендованих посад недоступна."));
            } catch (error) {
                if (token === sequence) results.textContent = error.message;
            }
        }
        if (block) find("", sequence);
        box.append(labelled(label, query), results);
        return box;
    }
    function person(role) {
        const box = el("div");
        const current = state.people.get(role);
        if (current) {
            const chosen = el("div","rs-notice mb-2",current.label);
            if (!ReportBody.inUse(state.layout,role)) chosen.append(button("Очистити", () => {
                if (S.clearRole(state,role)) notice("Разові виправлення попередньої особи скинуто.");
                state.people.delete(role);
                lastPreview = null;
                changed();
            }, "btn btn-sm btn-outline-secondary"));
            box.append(chosen);
        }
        box.append(search("Виберіть особу · " + role, item => {
            if (current?.id === item.id) return;
            if (S.clearRole(state,role)) notice("Разові виправлення попередньої особи скинуто.");
            state.people.set(role, item);
            lastPreview = null;
            changed();
        }));
        return box;
    }
    function peoplePanel() {
        const roles = [...new Set([...state.bodyRoles,...S.roles(state)])].filter(
            role => !S.addresses(state).some(a => a.role === role));
        const names = roles.map((role,index) => {
            const label = state.editing ? config.exampleName : state.people.get(role)?.label || role;
            return (index + 1) + " · " + label;
        });
        const card = shell(peopleCard,"Особи в рапорті", names.join("  •  ") || "Немає окремих учасників");
        if (expanded.has(peopleCard)) {
            roles.forEach((role, index) => {
                const heading = el("div","rs-row");
                heading.append(el("strong","rs-grow", (index+1) + " · " + role));
                if (role.startsWith("Інша особа")) heading.append(button("Прибрати особу",
                    () => bodyEditor.removePerson(role),"btn btn-sm btn-outline-danger"));
                card.panel.append(heading);
                card.panel.append(state.editing ? el("div","rs-sub",config.exampleName + " · приклад") : person(role));
            });
            bodyEditor.addPerson(card.panel,changed);
            if (!state.editing) {
                const date = input("Дата рапорту",state.date, text => {
                    state.date = text;
                    schedule();
                });
                date.maxLength = 10;
                date.placeholder = "дд.мм.рррр";
                card.panel.append(labelled("Дата рапорту · дд.мм.рррр", date));
            }
        }
        return card.node;
    }

    function chooseOverride(block, selection) {
        if (S.clearRole(state,block.role)) notice("Разові виправлення попереднього адресата скинуто.");
        if (selection) state.overrides.set(block.id, selection);
        else state.overrides.delete(block.id);
        lastPreview = null;
        changed();
    }
    async function persist(block, info, selection, control) {
        control.disabled = true;
        const office = block.office;
        try {
            if (selection === "standard") await post("/acting/"+info.appointment+"/end",{office});
            else await post("/acting",{office,performer:selection,expected:info.appointment});
            if (office === block.office && state.overrides.get(block.id) === selection) state.overrides.delete(block.id);
            state.mode = "current";
            lastPreview = null;
            changed();
            notice("Загальний вибір адресата оновлено.");
        } catch (error) { fail(error); }
        finally { control.disabled = false; }
    }
    function addressStatus(card, block, info) {
        if (!card.status) return;
        const {status, acting} = card;
        status.replaceChildren();
        if (acting) acting.checked = info.acting;
        if (info.warnings.length) {
            const warning = el("div","rs-notice rs-alert",info.warnings.join(" "));
            if (acting && !info.acting && info.vacant) warning.append(button("Вибрати Т.в.о.", () => chooseOverride(block,"pending")));
            status.append(warning);
        }
        if (state.editing) return;
        if (info.person) status.append(el("div","rs-sub",(info.acting ? "Виконує обов’язки · " : "За штатом · ") + info.person));
        const local = state.overrides.get(block.id);
        const restore = local === "standard" && info.appointment;
        const remember = local?.id && !info.vacant && !S.same(local, info.performer);
        if (restore || remember) {
            const hint = el("div","rs-notice");
            hint.append(el("span","",restore ? "Штатного повернуто лише в цьому рапорті" : "Т.в.о. вказано лише в цьому рапорті"));
            hint.append(button(restore ? "Повернути штатного в усіх" : "Запам’ятати для всіх рапортів",
                event => persist(block,info,local,event.currentTarget)));
            status.append(hint);
        }
        if (info.acting) {
            status.append(search("Хто тимчасово виконує обов’язки", row => {
                const ref = {source:row.source || "staff", id:row.id};
                chooseOverride(block, state.mode === "current" && S.same(ref,info.performer) && !info.vacant ? null : ref);
            }, block));
        }
        if (local) status.append(button("Скинути разовий вибір", () => chooseOverride(block,null), "btn btn-sm btn-outline-secondary"));
    }
    function addressPanel(card, block) {
        const sources = el("div","rs-sources");
        function office(source, id) {
            block.office = {source,id};
            delete block.candidates;
            chooseOverride(block,null);
        }
        const current = block.office.source;
        for (const [key, title] of [["staff","Командири підрозділу"],["directory","Командування частини"]]) {
            const option = check(title, current === key, () => office(key,config[key][0].id), "source-"+block.id);
            option.firstChild.disabled = !config[key].length;
            sources.append(option);
        }
        const positions = config[current].map(p => [p.id,p.label]);
        if (!config[current].some(p => p.id === block.office.id)) positions.unshift([block.office.id,"Посада недоступна"]);
        const row = el("div","rs-row");
        row.append(labelled("Посада",select("Посада адресата", positions, block.office.id, id => office(current,Number(id)))));
        if (!state.editing) {
            const acting = check("Т.в.о.", false, on => chooseOverride(block,on ? "pending" : "standard"));
            card.acting = acting.firstChild;
            row.append(acting);
        }
        card.status = el("div","d-grid gap-2");
        card.panel.append(el("div","rs-label","Кому пишемо"), sources, row, card.status);
        if (state.editing) {
            const details = el("details"), list = el("div","rs-candidates");
            details.append(el("summary","","Рекомендовані посади для Т.в.о."));
            const filter = input("Пошук посади", "", term => {
                for (const option of list.children) option.hidden = !option.textContent.toLowerCase().includes(term.toLowerCase());
            });
            filter.placeholder = "Пошук посади";
            details.ontoggle = async () => {
                if (!details.open || list.childElementCount) return;
                try {
                    const positions = await post("/search", {office:block.office,positions_only:true});
                    const available = new Map(positions.map(pos => [pos.id,pos.label]));
                    if (current === "staff") available.delete(block.office.id);
                    for (const id of block.candidates || []) {
                        if (!available.has(id)) available.set(id, "Посада недоступна · ID " + id);
                    }
                    for (const [id,label] of available) {
                        list.append(check(label,block.candidates?.includes(id), on => {
                            const chosen = new Set(block.candidates || []);
                            if (on) chosen.add(id); else chosen.delete(id);
                            block.candidates = [...chosen];
                            dirty = JSON.stringify(state.layout) !== saved;
                        }));
                    }
                    if (!available.size) list.textContent = "Інших чинних посад немає.";
                    filter.dispatchEvent(new Event("input"));
                } catch (error) { list.textContent = error.message; }
            };
            details.append(filter,list);
            card.panel.append(details);
        }
    }
    function signaturePanel(card, block) {
        const options = [["author","Автор рапорту"]];
        state.layout.reports.forEach((report, i) => {
            for (const addr of report.blocks.filter(b => b.type === "address")) {
                options.push([addr.id,"Адресат рапорту " + (i+1) + " · " + addr.role]);
            }
        });
        options.push(["person","Інша особа"]);
        const source = block.source;
        card.panel.append(labelled("Хто підписує",select("Хто підписує", options, source.block_id || source.kind, value => {
            if (value === "author") block.source = {kind:value};
            else if (value === "person") block.source = {kind:value,role:S.nextRole(state,"Підписант")};
            else {
                const report = state.layout.reports.find(r => r.blocks.some(b => b.id === value));
                block.source = {kind:"address",report_id:report.id,block_id:value};
            }
            changed();
        })));
        if (!state.editing && source.kind === "person") card.panel.append(person(source.role));
    }

    function arrows(list, index, label) {
        const wrap = el("div","d-flex");
        for (const delta of [-1,1]) {
            const btn = button(delta === -1 ? "↑" : "↓", () => {
                if (S.move(list,index,index+delta)) changed();
            }, "rs-icon", label + (delta === -1 ? " вгору" : " вниз"));
            btn.disabled = !list[index+delta];
            wrap.append(btn);
        }
        return wrap;
    }
    function fieldsPanel(card, report, block) {
        const role = block.role || S.signer(state,report,block);
        block.fields.forEach((item,i) => {
            const field = catalog.fields[item.field];
            const format = field.formats[item.format];
            const section = el("div","rs-field"), row = el("div","rs-field-line");
            const key = S.correction(role,item);
            if (item.enabled) section.dataset.enabled = "";
            const automatic = item.field === "date" ? "Дата рапорту" : "З бази";
            const source = select("Джерело · " + field.label, [["auto",automatic],["manual","Вручну"]],
                item.manual ? "manual" : "auto", value => {
                    if (value === "auto") {
                        delete item.manual;
                        state.corrections.delete(key);
                    } else item.manual = true;
                    changed();
                });
            source.dataset.source = "";
            row.append(check(field.label,item.enabled, on => {item.enabled = on; changed();}),source);
            if (format.cases.length) {
                row.append(select("Відмінок · " + field.label, format.cases.map(c => [c,catalog.cases[c].split(" — ")[0]]), item.case, value => {
                    item.case = value;
                    changed();
                }));
            } else row.append(el("span","rs-sub","Без відмінка"));
            const controls = arrows(block.fields,i,"Поле");
            controls.append(button("×", () => {
                block.fields.splice(i,1);
                changed();
            }, "rs-icon", "Прибрати поле " + field.label));
            row.append(controls);
            section.append(row);
            if (item.manual && !state.editing) {
                const text = input("Вручну · "+field.label, state.corrections.get(key) || "",
                    value => correct(key,value));
                text.dataset.manual = key;
                text.placeholder = item.field === "date" ? "дд.мм.рррр" : "Значення лише для цього рапорту";
                if (item.field === "date") text.maxLength = 10;
                section.append(text);
            }
            if (Object.keys(field.formats).length > 1 || format.registers.length > 1) {
                const detail = el("details"), options = el("div","rs-row");
                detail.append(el("summary","", [format.label, catalog.registers[item.register]].join(" · ")));
                if (Object.keys(field.formats).length > 1) {
                    options.append(labelled("Формат",select("Формат · "+field.label,
                        Object.entries(field.formats).map(([id,f]) => [id,f.label]),item.format, value => {
                            const next = S.fieldFor(catalog,item.field,block.type,value);
                            const settings = field.formats[value];
                            if (settings.cases.includes(item.case)) next.case = item.case;
                            if (settings.registers.includes(item.register)) next.register = item.register;
                            Object.assign(item,next,{enabled:item.enabled});
                            changed();
                        })));
                }
                if (format.registers.length > 1) options.append(labelled("Літери",select("Літери · "+field.label,
                    format.registers.map(k => [k,catalog.registers[k]]), item.register, value => {
                        item.register = value;
                        changed();
                    })));
                detail.append(options);
                section.append(detail);
            }
            card.panel.append(section);
        });
        const options = [["","+ Додати поле в блок"]];
        for (const [code, field] of Object.entries(catalog.fields)) {
            if (code !== "text") options.push([code,field.label]);
        }
        card.panel.append(select("Додати поле в блок", options, "", code => {
            if (!code) return;
            block.fields.push(S.fieldFor(catalog,code,block.type));
            changed();
        }));
    }
    function shell(id, title, summary) {
        const open = expanded.has(id);
        const node = el("section","rs-card" + (open ? " rs-open" : ""));
        const bar = el("div","rs-bar"), sub = el("span","rs-sub",summary);
        const toggle = button("", () => {
            if (open) expanded.delete(id); else expanded.add(id);
            active = open ? null : id;
            render();
            preview.highlight(active);
            cards.get(id).toggle.focus({preventScroll:true});
        },"rs-toggle");
        toggle.setAttribute("aria-expanded",String(open));
        toggle.append(el("strong","", title),sub);
        bar.append(toggle);
        const panel = el("div","rs-panel");
        node.append(bar);
        if (open) node.append(panel);
        const card = {node,bar,toggle,panel,sub};
        cards.set(id,card);
        return card;
    }
    function remove(report,block) {
        const count = S.remove(state,report,block);
        changed();
        notice((block ? "Блок прибрано." : "Рапорт прибрано.") + (count ? " Залежні підписи переведено на автора." : ""));
        message.append(button("Скасувати вилучення", () => {
            state.undo?.();
            changed();
            notice("");
        }));
    }
    function titlePanel(card,block) {
        const label = "Текст заголовка";
        const field = input(label,block.text,value => {
            block.text = value.trim() || config.defaultTitle;
            draftChanged();
        });
        card.titleInput = field;
        field.maxLength = config.maxTitle;
        field.placeholder = config.defaultTitle;
        field.onblur = () => { field.value = block.text; };
        const reset = button("Повернути «РАПОРТ»", () => {
            field.value = block.text = config.defaultTitle;
            draftChanged();
            field.focus();
        },"btn btn-sm btn-outline-secondary");
        const row = el("div","rs-row justify-content-between");
        row.append(el("span","rs-sub","По центру · 16 пт"),reset);
        card.panel.append(labelled(label,field),row);
    }
    function blockCard(report,block,index) {
        const card = shell(block.id, config.labels[block.type], "");
        card.node.dataset.block = block.id;
        card.node.dataset.kind = block.type;
        const grip = el("span","rs-grip","⠿");
        grip.title = "Перетягніть, щоб змінити порядок";
        grip.draggable = true;
        grip.ondragstart = event => {
            drag = {report,index};
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain",block.id);
        };
        grip.ondragend = () => { drag = null; };
        card.node.ondragover = event => {
            if (drag?.report !== report) return;
            event.preventDefault();
            card.node.classList.add("rs-over");
        };
        card.node.ondragleave = () => card.node.classList.remove("rs-over");
        card.node.ondrop = event => {
            event.preventDefault();
            card.node.classList.remove("rs-over");
            if (drag?.report === report && S.move(report.blocks,drag.index,index)) changed();
            drag = null;
        };
        card.bar.prepend(grip);
        card.bar.append(arrows(report.blocks,index,"Блок"));
        if (block.type !== "title") {
            card.bar.append(button("×",() => remove(report,block),"rs-icon","Прибрати блок"));
        }
        if (block.type === "approval") {
            card.sub.textContent = "Місце в рапорті. Налаштування з’являться згодом.";
            card.panel.append("Погоджувачі з’являться згодом. До Word цей блок не додається.");
        }
        if (expanded.has(block.id)) {
            if (block.type === "title") titlePanel(card,block);
            if (block.type === "address") addressPanel(card,block);
            if (block.type === "signature") signaturePanel(card,block);
            if (block.fields) fieldsPanel(card,report,block);
            if (block.type === "body") bodyEditor.attach(card,report,block);
        }
        return card.node;
    }
    function hydrate(result) {
        for (const report of result.reports) {
            for (const block of report.blocks) {
                const card = cards.get(block.id);
                if (!card || block.type === "approval") continue;
                card.parts = block.lines.flatMap(line => line.fragments).filter(p => p.type === "field");
                card.updateBody?.(result.originals);
                const lines = block.lines.map(line => line.fragments.map(p => p.value).join("").trim()).filter(Boolean);
                card.sub.textContent = lines.join(" · ").slice(0,220) || (block.type === "body" ? "Порожній абзац" : "Поля вимкнено");
                const info = result.addresses[block.id];
                if (info && card.status && card.lastStatus !== JSON.stringify(info)) {
                    card.lastStatus = JSON.stringify(info);
                    addressStatus(card,card.block,info);
                }
            }
        }
    }
    function render() {
        const top = byId("rs-editor").scrollTop;
        for (const button of document.querySelectorAll("[data-mode]")) {
            button.setAttribute("aria-pressed", String(button.dataset.mode === state.mode));
        }
        cards.clear();
        root.replaceChildren(peoplePanel());
        state.layout.reports.forEach((report, i) => {
            const section = el("div","rs-report");
            const heading = el("div","rs-report-heading");
            const addr = report.blocks.find(b => b.type === "address");
            const target = addr && config[addr.office.source].find(p => p.id === addr.office.id);
            heading.append(el("h2","","Рапорт " + (i+1)), el("span","rs-sub",report.author + (target ? " → "+target.label : "")));
            if (state.layout.reports.length > 1) heading.append(button("×", () => remove(report), "rs-icon", "Прибрати рапорт "+(i+1)));
            section.append(heading);
            report.blocks.forEach((block,index) => {
                section.append(blockCard(report,block,index));
                cards.get(block.id).block = block;
            });
            const tools = el("div","rs-tools"), choices = el("div","rs-row");
            choices.hidden = true;
            const add = button("+ Додати блок", () => {
                choices.hidden = !choices.hidden;
                add.setAttribute("aria-expanded",String(!choices.hidden));
            });
            add.disabled = report.blocks.length >= config.maxBlocks;
            tools.append(add,choices);
            for (const [kind,label] of Object.entries(config.labels)) {
                if (kind === "title") continue;
                choices.append(button(label, () => {
                    try {
                        const item = S.addBlock(state,config,report,kind);
                        changed();
                        openBlock(item.id);
                    } catch (error) { fail(error); }
                }, "btn btn-sm btn-outline-secondary"));
            }
            section.append(tools);
            root.append(section);
        });
        const more = button("+ Додати рапорт", () => {
            try {
                const report = S.addReport(state,config);
                changed();
                openBlock(report.blocks[0].id);
            } catch (error) { fail(error); }
        }, "btn btn-sm btn-outline-secondary");
        more.disabled = state.layout.reports.length >= config.maxReports;
        root.append(more);
        if (lastPreview) hydrate(lastPreview);
        byId("rs-editor").scrollTop = top;
    }

    for (const btn of document.querySelectorAll("[data-mode]")) btn.onclick = () => {
        if (state.mode === btn.dataset.mode) return;
        state.mode = btn.dataset.mode;
        state.overrides.clear();
        for (const address of S.addresses(state)) S.clearRole(state,address.role);
        lastPreview = null;
        changed();
    };
    if (state.editing) {
        window.addEventListener("beforeunload", event => {
            if (!dirty) return;
            event.preventDefault();
            event.returnValue = true;
        });
        byId("save-layout").onclick = async event => {
            const save = event.currentTarget;
            save.disabled = true;
            const snapshot = JSON.stringify(state.layout);
            try {
                const result = await post("/layouts/"+config.id+"/update",{revision:state.revision,layout:state.layout});
                state.revision = result.revision;
                saved = snapshot;
                dirty = JSON.stringify(state.layout) !== saved;
                notice(dirty ? "Макет збережено. Є нові незбережені зміни." : "Макет збережено.");
            } catch (error) { fail(error); }
            finally { save.disabled = false; }
        };
    } else {
        byId("save-word").onclick = async event => {
            const save = event.currentTarget, ticket = generation;
            save.disabled = true;
            try {
                const file = await post("/word",S.payload(state));
                if (ticket !== generation) return notice("Дані змінилися. Збережіть Word ще раз.");
                if (file.errors) {
                    showErrors = true;
                    errors(file.errors);
                    preview.panel("editor");
                    byId("rs-editor").scrollTop = 0;
                    return;
                }
                const url = URL.createObjectURL(file);
                const link = el("a");
                link.href = url;
                link.download = "report.docx";
                link.click();
                setTimeout(() => URL.revokeObjectURL(url), 30000);
                notice("Документ Word сформовано.");
            } catch (error) { fail(error); }
            finally { save.disabled = false; }
        };
    }
    render();
    schedule();
})();
