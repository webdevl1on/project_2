"use strict";
/* One editor per open body. Only plain text and catalog choices enter the model. */
window.reportEditor = function ({state, config, el, button, check, select, labelled, input,
    search, changed, draftChanged, correct, notice, highlight}) {
    const B = ReportBody, S = ReportState, catalog = config.catalog;
    const sessions = new WeakMap();
    const registers = {keep:"Як у базі",first:"Перша велика",upper:"ВСІ ВЕЛИКІ",lower:"всі малі"};
    const personal = new Set(["birth_date","personal_number","tax_number","passport","issued",
        "actual","registration","phones","mob_date","tcc"]);
    const fields = Object.entries(catalog.fields).filter(([code]) => code !== "text");
    const fieldOptions = fields.map(([code,item]) => [code,item.label]);
    const segmenter = new Intl.Segmenter("uk",{granularity:"grapheme"});
    function name(role) {
        const number = state.bodyRoles.indexOf(role)+1;
        const person = state.people.get(role);
        return number + " · " + role + (person ? " · " + person.label : "");
    }
    function tint(node, role) {
        node.dataset.person = state.bodyRoles.indexOf(role)+1;
        node.style.setProperty("--role-hue", (210 + (node.dataset.person-1)*317) % 360);
    }
    function addPerson(container, selectRole) {
        const add = button("+ Особа", () => {
            function accept(person) {
                const role = S.nextRole(state,"Інша особа");
                state.bodyRoles.push(role);
                if (person) state.people.set(role,person);
                selectRole(role);
            }
            if (state.editing) return accept(null);
            if (picker.childElementCount) return picker.replaceChildren();
            picker.append(search("Знайти особу в підрозділі", accept));
            picker.querySelector("input").focus();
        },"btn btn-sm btn-outline-secondary");
        const picker = el("div","rb-picker");
        container.append(add,picker);
    }
    function removePerson(role) {
        if (B.inUse(state.layout,role)) {
            notice("Спочатку замініть або приберіть усі поля цієї особи.",true);
            return;
        }
        state.bodyRoles.splice(state.bodyRoles.indexOf(role),1);
        state.people.delete(role);
        S.clearRole(state,role);
        for (const report of state.layout.reports) {
            for (const block of report.blocks) {
                if (block.type !== "body") continue;
                if (block.role === role) block.role = report.author;
                const session = sessions.get(block);
                if (!session) continue;
                if (session.role === role) session.role = report.author;
                // An undo must not reintroduce a removed participant.
                for (const stack of [session.undo,session.redo]) {
                    if (stack.some(item => item.block.role === role || B.references(item.block).has(role))) stack.length = 0;
                }
            }
        }
        changed();
        notice("Особу прибрано.");
    }

    function attach(card, report, block) {
        if (!sessions.has(block)) {
            const end = B.units(block.paragraphs).length;
            sessions.set(block,{range:[end,end],role:block.role || report.author,
                selected:-1,undo:[],redo:[]});
        }
        const session = sessions.get(block);
        const people = el("div","rb-people");
        const toolbar = el("div","rs-row rb-toolbar");
        const editor = el("div","rs-body");
        editor.contentEditable = "plaintext-only";
        editor.setAttribute("role","textbox");
        editor.setAttribute("aria-multiline","true");
        editor.setAttribute("aria-label","Текст рапорту");
        editor.spellcheck = false;
        editor.lang = "uk";
        editor.setAttribute("autocorrect","off");
        const menu = el("div","rb-menu");
        const settings = el("div","rb-settings");
        menu.hidden = true;
        let composition = null, updateValue;
        const markers = () => editor.querySelectorAll("mark");
        const selected = () => B.fields(block)[session.selected];
        const roleOf = field => block.single_person ? block.role : field.role;
        const choices = () => state.bodyRoles.map(role => [role,name(role)]);

        function peopleControls() {
            people.replaceChildren(check("Усі дані в тексті належать одній особі",block.single_person,on => {
                const roles = B.references(block);
                if (on && roles.size > 1 && !window.confirm(
                    "Замінити дані всіх осіб у цьому тексті на дані обраної особи? " + name(session.role))) {
                    peopleControls();
                    return;
                }
                const role = on && roles.size === 1 ? [...roles][0] : session.role;
                assign(on,role);
            }));
            const row = el("div","rs-row");
            people.append(row);
            if (block.single_person) {
                row.append(select("Чиї дані в тексті",choices(),block.role,role => assign(true,role)));
            } else {
                people.insertBefore(el("small","rs-sub","Виберіть особу для нових полів. Номер і колір позначають її дані."),row);
                for (const role of state.bodyRoles) {
                    const chip = button(name(role),() => {
                        session.role = role;
                        peopleControls();
                    },"rb-chip");
                    chip.setAttribute("aria-pressed",String(role === session.role));
                    tint(chip,role);
                    row.append(chip);
                }
            }
            addPerson(row,role => {
                session.role = role;
                if (block.single_person) assign(true,role);
                changed();
            });
        }
        function assign(single,role) {
            remember();
            session.role = role;
            B.assign(block,single,role);
            refresh();
        }

        // One DOM child per fragment, newline, or terminal caret stop.
        const size = node => node.nodeType === Node.TEXT_NODE ? node.length : node.matches("mark") ? 1 : 0;
        function position(node,offset) {
            let count = 0;
            for (let i=0; i<editor.childNodes.length; i++) {
                const child = editor.childNodes[i];
                if (node === editor && i === offset) break;
                if (child === node) return count + Math.min(size(child),offset);
                if (child.contains(node)) return count + (offset ? 1 : 0);
                count += size(child);
            }
            return count;
        }
        function selection() {
            const sel = window.getSelection();
            if (!composition && sel.rangeCount && editor.contains(sel.anchorNode) && editor.contains(sel.focusNode)) {
                const r = sel.getRangeAt(0);
                session.range = [position(r.startContainer,r.startOffset),position(r.endContainer,r.endOffset)];
            }
            return session.range;
        }
        function caret(index) {
            editor.focus({preventScroll:true});
            session.range = [index,index];
            let remaining = index;
            for (let i=0; i<editor.childNodes.length; i++) {
                const node = editor.childNodes[i];
                if (node.nodeType === Node.TEXT_NODE && remaining <= node.length) {
                    window.getSelection().collapse(node,remaining);
                    return;
                }
                if (!remaining) {
                    window.getSelection().collapse(editor,i);
                    return;
                }
                remaining -= size(node);
            }
        }
        function markerOffset(index) {
            return position(editor,Array.from(editor.childNodes).indexOf(markers()[index]));
        }
        function draw() {
            const nodes = document.createDocumentFragment();
            let index = 0;
            block.paragraphs.forEach((line,row) => {
                if (row) nodes.append("\n");
                for (const part of line) {
                    if (part.type === "text") {
                        nodes.append(part.text);
                        continue;
                    }
                    const i = index++, role = roleOf(part);
                    const label = catalog.fields[part.field].label;
                    const prefix = block.single_person ? "" : (state.bodyRoles.indexOf(role)+1) + " · ";
                    const mark = el("mark","",prefix + label);
                    mark.contentEditable = "false";
                    mark.tabIndex = 0;
                    mark.setAttribute("role","button");
                    mark.title = name(role) + " · " + catalog.fields[part.field].formats[part.format].label;
                    tint(mark,role);
                    mark.onclick = () => activate(i);
                    mark.onkeydown = event => {
                        if (event.key === "Tab" || event.ctrlKey || event.metaKey) return;
                        event.stopPropagation();
                        const offset = markerOffset(i);
                        if ([" ","Enter"].includes(event.key)) activate(i,true);
                        else if (event.key === "ArrowLeft") caret(offset);
                        else if (event.key === "ArrowRight") caret(offset+1);
                        else if (["Backspace","Delete"].includes(event.key)) edit("",[offset,offset+1]);
                        else return;
                        event.preventDefault();
                    };
                    nodes.append(mark);
                }
            });
            nodes.append(el("br"));
            editor.replaceChildren(nodes);
        }
        function snapshot() {
            return {block:structuredClone(block), range:[...session.range], role:session.role};
        }
        function remember() {
            session.undo.push(snapshot());
            if (session.undo.length > 100) session.undo.shift();
            session.redo.length = 0;
        }
        function history(redo) {
            const from = redo ? session.redo : session.undo;
            if (!from.length) return;
            (redo ? session.undo : session.redo).push(snapshot());
            const previous = from.pop();
            delete block.role;
            Object.assign(block,previous.block);
            session.role = previous.role;
            session.selected = -1;
            refresh();
            caret(previous.range[1]);
        }
        function refresh(updatePeople=true) {
            card.parts = [];
            if (updatePeople) peopleControls();
            draw();
            showSettings();
            draftChanged();
        }
        function edit(value,range=selection()) {
            const [start,end] = range;
            if (value === "" && start === end) return;
            const result = B.replace(block,start,end,value);
            if (typeof value === "string" && value.length) {
                const count = result.paragraphs.flat().reduce((n,p) =>
                    n + (p.type === "text" ? Array.from(p.text).length : 0),0);
                if (count > config.maxText) {
                    draw();
                    caret(start);
                    notice("У тілі дозволено до " + config.maxText + " символів.",true);
                    return;
                }
            }
            remember();
            block.paragraphs = result.paragraphs;
            session.selected = typeof value === "string" ? -1 : B.fields(block).indexOf(value);
            menu.hidden = true;
            refresh(false);
            caret(result.cursor);
        }
        function erase(back) {
            const [start,end] = selection();
            if (start !== end) return edit("",[start,end]);
            const items = B.units(block.paragraphs);
            const target = back ? start-1 : start;
            if (target < 0 || target >= items.length) return;
            const text = items.map(i => typeof i === "string" ? i : "\n").join("");
            const unit = segmenter.segment(text).containing(target);
            edit("",[unit.index,unit.index+unit.segment.length]);
        }
        function insert(code,format) {
            const field = B.createField(catalog,code,format);
            if (!block.single_person) field.role = session.role;
            edit(field,session.range);
        }
        function crossMarker(back) {
            const [start,end] = selection();
            if (start !== end) return false;
            const item = B.units(block.paragraphs)[back ? start-1 : start];
            if (item?.type !== "field") return false;
            caret(start + (back ? -1 : 1));
            return true;
        }
        function activate(index,focus=false) {
            session.selected = index;
            const end = markerOffset(index)+1;
            session.range = [end,end];
            menu.hidden = true;
            showSettings();
            if (focus) settings.querySelector("select").focus();
        }
        function showSettings() {
            const part = selected();
            settings.hidden = !part;
            settings.replaceChildren();
            updateValue = null;
            markers().forEach((mark,i) => mark.setAttribute("aria-pressed",String(i===session.selected)));
            highlight(block.id,card.parts?.[session.selected]?.slot);
            if (!part) return;
            const field = catalog.fields[part.field], format = field.formats[part.format];
            const key = S.correction(roleOf(part),part);
            function change(patch) {
                remember();
                Object.assign(part,patch);
                refresh();
            }
            if (!block.single_person) settings.append(labelled("Чиї дані",
                select("Чиї дані",choices(),part.role,role => change({role}))));
            const grid = el("div","rb-grid");
            grid.append(labelled("Поле",select("Поле",fieldOptions,part.field,
                code => change(B.createField(catalog,code,null,part)))));
            if (Object.keys(field.formats).length > 1) grid.append(labelled("Формат",
                select("Формат поля",Object.entries(field.formats).map(([id,f]) => [id,f.label]),part.format,
                    fmt => change(B.createField(catalog,part.field,fmt,part)))));
            if (format.cases.length) grid.append(labelled("Відмінок",
                select("Відмінок",format.cases.map(c => [c,catalog.cases[c]]),part.case,c => change({case:c}))));
            settings.append(grid);
            let value, reset, source;
            if (!state.editing) {
                value = input("Значення в цьому рапорті","",text => {
                    correct(key,text);
                    updateValue();
                });
                value.dataset.manual = key;
                if (part.field === "date") {
                    value.maxLength = 10;
                    value.placeholder = "дд.мм.рррр";
                }
                source = el("span");
                reset = el("div","rb-reset");
                reset.append(source,button("Повернути з бази",() => {
                    correct(key);
                    updateValue();
                },"btn btn-sm btn-outline-secondary"));
                settings.append(labelled("Значення в цьому рапорті",value),reset);
            }
            if (format.registers.length > 1) {
                const row = el("div","rs-row");
                for (const [code,label] of Object.entries(registers)) {
                    if (!format.registers.includes(code)) continue;
                    const btn = button(label,()=>change({register:code}),"btn btn-sm btn-outline-secondary");
                    btn.setAttribute("aria-pressed",String(code===part.register));
                    row.append(btn);
                }
                settings.append(el("strong","","Літери"),row);
            }
            const footer = el("div","rs-row"), sample = el("div","rs-grow");
            const output = el("strong");
            sample.append(el("div","rs-sub","У рапорті буде"),output);
            footer.append(sample,button("Прибрати поле",() => {
                const offset = markerOffset(session.selected);
                edit("",[offset,offset+1]);
            },"btn btn-sm btn-outline-danger"));
            settings.append(footer);
            updateValue = () => {
                const fragment = card.parts?.[session.selected];
                output.textContent = fragment?.correction_key === key ? fragment.value : "…";
                if (!value) return;
                const original = card.originals?.[key] || "";
                const corrected = state.corrections.has(key);
                if (document.activeElement !== value) value.value = state.corrections.get(key) ?? original;
                reset.hidden = !corrected;
                source.textContent = "Змінено лише тут. У базі — " + (original || "немає значення");
                value.classList.toggle("rb-changed",corrected);
            };
            updateValue();
        }

        function palette() {
            const groups = ["Особа та служба","Особисті дані","Інше"].map(label => {
                const row = el("div","rs-row");
                menu.append(el("strong","rs-sub",label),row);
                return row;
            });
            for (const [code,field] of fields) {
                const row = groups[code==="date" ? 2 : personal.has(code) ? 1 : 0];
                row.append(button(field.label,()=>insert(code),"btn btn-sm btn-outline-secondary"));
                if (code === "full_name") {
                    for (const [fmt,label] of [["sign","Ім’я ПРІЗВИЩЕ"],["initials","Прізвище, ініціали"]]) {
                        if (field.formats[fmt]) row.append(button(label,()=>insert(code,fmt),"btn btn-sm btn-outline-secondary"));
                    }
                }
            }
        }
        const toggle = button("+ Вставити поле",() => {
            if (!menu.childElementCount) palette();
            menu.hidden = !menu.hidden;
            if (!menu.hidden) menu.querySelector("button").focus();
        });
        // Redrawing markers while the checkbox has focus collapses the browser's
        // inactive selection. Keep the range captured on blur in that case.
        toggle.onmousedown = () => {
            if (document.activeElement === editor) selection();
        };
        toolbar.append(el("strong","","Текст"),toggle);
        card.panel.append(people,toolbar,editor,menu,settings);

        // Use browser selection and composition, never browser-generated markup.
        editor.onblur = selection;
        editor.onkeyup = selection;
        editor.onmouseup = selection;
        editor.onkeydown = event => {
            if (event.isComposing || composition) return;
            const ctrl = event.ctrlKey || event.metaKey;
            const key = event.key;
            if (ctrl && ["KeyZ","KeyY"].includes(event.code)) history(event.shiftKey || event.code==="KeyY");
            else if (key === "Enter") edit("\n");
            else if (!ctrl && ["Backspace","Delete"].includes(key)) erase(key==="Backspace");
            else if (!ctrl && !event.shiftKey && !event.altKey && ["ArrowLeft","ArrowRight"].includes(key)) {
                if (!crossMarker(key==="ArrowLeft")) return;
            }
            else if (key === "Escape") {
                session.selected = -1;
                menu.hidden = true;
                showSettings();
            } else return;
            event.preventDefault();
        };
        editor.onbeforeinput = event => {
            if (event.isComposing || composition) return;
            const type = event.inputType;
            if (!event.cancelable) {
                selection();
                return;
            }
            event.preventDefault();
            if (type === "historyUndo" || type === "historyRedo") history(type==="historyRedo");
            else if (type === "insertLineBreak" || type === "insertParagraph") edit("\n");
            else if (type.startsWith("delete")) erase(type.endsWith("Backward"));
            else if (type.startsWith("insert") && event.data != null) edit(event.data);
        };
        editor.addEventListener("compositionstart", () => { composition = [...selection()]; });
        editor.addEventListener("compositionend", event => {
            const range = composition;
            composition = null;
            if (range && event.data) edit(event.data,range);
            else {
                draw();
                caret(session.range[0]);
            }
        });
        editor.oninput = event => {
            if (composition || event.isComposing) return;
            if (event.data) edit(event.data,session.range);
            else {
                draw();
                caret(session.range[1]);
            }
        };
        editor.onpaste = event => {
            event.preventDefault();
            const text = event.clipboardData.getData("text/plain");
            if (text.length > config.maxText*2 && Array.from(text.replace(/[\r\n]/g,"")).length > config.maxText) {
                notice("У тілі дозволено до " + config.maxText + " символів.",true);
                return;
            }
            if (text) edit(text);
        };
        editor.oncut = event => {
            event.preventDefault();
            const [a,b] = selection();
            const text = B.units(block.paragraphs).slice(a,b).map(part =>
                typeof part === "string" ? part : catalog.fields[part.field].label).join("");
            event.clipboardData.setData("text/plain",text);
            edit("",[a,b]);
        };
        editor.ondrop = event => event.preventDefault();
        menu.onkeydown = event => {
            if (event.key === "Escape") {
                menu.hidden = true;
                caret(session.range[1]);
            }
        };
        card.updateBody = originals => {
            card.originals = originals;
            markers().forEach((mark,i) => {
                const fragment = card.parts[i];
                mark.classList.toggle("rb-changed",!!fragment?.corrected);
                const node = document.querySelector('#rs-paper [data-slot="'+fragment?.slot+'"]');
                if (node) {
                    tint(node,fragment.choice.role);
                    node.classList.add("rb-value");
                    node.title = mark.title;
                }
            });
            highlight(block.id,card.parts[session.selected]?.slot);
            updateValue?.();
        };
        card.selectField = index => {
            const mark = markers()[index];
            if (!mark) return;
            activate(index);
            mark.scrollIntoView({block:"center"});
            mark.focus({preventScroll:true});
        };
        peopleControls();
        draw();
        showSettings();
    }
    return {attach,addPerson,removePerson};
};
