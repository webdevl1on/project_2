/* No DOM, requests or persistence. A draft owns a copy of the versioned layout. */
(function (root, factory) {
    if (typeof module !== "undefined") module.exports = factory(require("./report_body.js"));
    else root.ReportState = factory(root.ReportBody);
})(globalThis, Body => {
    "use strict";

    function start(config) {
        const state = {
            layout: structuredClone(config.layout), revision: config.revision,
            editing: config.editing, mode: config.editing ? "standard" : "current",
            date: config.date, people: new Map(), overrides: new Map(), corrections: new Map(),
            undo: null, serial: 0
        };
        // Deleted items may return via undo. Their keys still own draft-only values.
        state.initialIds = new Set([...state.layout.reports, ...blocks(state)].map(item => item.id));
        state.bodyRoles = Body.bodyRoles(state.layout);
        state.usedRoles = new Set([...state.bodyRoles, ...roles(state), ...addresses(state).map(a => a.role)]);
        return state;
    }
    const blocks = state => state.layout.reports.flatMap(report => report.blocks);
    const addresses = state => blocks(state).filter(block => block.type === "address");
    const split = value => Math.max(30, Math.min(70, Math.round(value)));
    const same = (a, b) => Boolean(a && b && a.source === b.source && a.id === b.id);

    function signer(state, report, block) {
        const source = block.source;
        if (source.kind === "author") return report.author;
        if (source.kind === "person") return source.role;
        return addresses(state).find(a => a.id === source.block_id)?.role;
    }
    function roles(state) {
        const all = new Set();
        for (const report of state.layout.reports) {
            all.add(report.author);
            for (const block of report.blocks) {
                if (block.type === "signature") all.add(signer(state, report, block));
                if (block.type !== "body") continue;
                for (const part of block.paragraphs.flat()) {
                    if (part.type === "field") all.add(block.single_person ? block.role : part.role);
                }
            }
        }
        for (const address of addresses(state)) all.delete(address.role);
        return Array.from(all);
    }
    function nextRole(state, base) {
        let role = base;
        for (let i = 2; state.usedRoles.has(role); i++) role = base + " " + i;
        state.usedRoles.add(role);
        return role;
    }
    function nextId(state) {
        let id;
        do { id = "block-" + ++state.serial; } while (state.initialIds.has(id));
        return id;
    }
    function addBlock(state, config, report, type, previous) {
        if (report.blocks.length >= config.maxBlocks) throw Error("Досягнуто обмеження кількості блоків.");
        const block = {type, id: nextId(state)};
        if (type === "title") {
            if (report.blocks.some(item => item.type === "title")) throw Error("У рапорті вже є заголовок.");
            block.text = config.defaultTitle;
        }
        if (type === "address") {
            const source = config.staff.length ? "staff" : "directory";
            if (!config[source].length) throw Error("Спершу створіть посаду у довіднику.");
            block.office = {source, id: config[source][0].id};
            block.role = nextRole(state, "Адресат");
        }
        if (type === "signature") {
            const address = previous?.blocks.find(item => item.type === "address");
            block.source = address ? {kind:"address", report_id:previous.id, block_id:address.id} : {kind:"author"};
        }
        if (config.defaults[type]) block.fields = structuredClone(config.defaults[type]);
        if (type === "body") Object.assign(block, {single_person:true, role:report.author, paragraphs:[[]]});
        report.blocks.push(block);
        return block;
    }
    function addReport(state, config) {
        const reports = state.layout.reports;
        if (reports.length >= config.maxReports) throw Error("Досягнуто обмеження кількості рапортів.");
        const previous = reports.at(-1);
        const report = {id:nextId(state), author:reports[0].author, blocks:[]};
        addBlock(state, config, report, "address");
        reports.push(report);
        addBlock(state, config, report, "title");
        addBlock(state, config, report, "body");
        addBlock(state, config, report, "signature", previous);
        addBlock(state, config, report, "approval");
        return report;
    }
    function move(items, from, to) {
        if (from === to || Math.min(from, to) < 0 || Math.max(from, to) >= items.length) return false;
        items.splice(to, 0, items.splice(from, 1)[0]);
        return true;
    }
    function remove(state, report, block) {
        const list = block ? report.blocks : state.layout.reports;
        if (block?.type === "title" || (!block && list.length <= 1)) return;
        const item = block || report;
        const index = list.indexOf(item);
        const removed = block ? [block] : report.blocks;
        const links = [];
        list.splice(index, 1);
        for (const sign of blocks(state).filter(b => b.source?.kind === "address")) {
            if (removed.some(b => b.id === sign.source.block_id)) {
                links.push([sign, sign.source]);
                sign.source = {kind:"author"};
            }
        }
        state.undo = () => {
            list.splice(index, 0, item);
            for (const [sign, source] of links) {
                if (sign.source.kind === "author") sign.source = source;
            }
            state.undo = null;
        };
        return links.length;
    }
    function clearRole(state, role) {
        const before = state.corrections.size;
        for (const key of state.corrections.keys()) {
            if (key.startsWith(role + ":")) state.corrections.delete(key);
        }
        return before !== state.corrections.size;
    }
    const correction = (role, field) => [role, field.field, field.format, field.case].join(":");
    function payload(state) {
        const active = new Set(roles(state));
        const ids = new Set(addresses(state).map(a => a.id));
        const body = {layout:state.layout, mode:state.mode, example:state.editing, date:state.date};
        if (!state.editing) {
            body.people = Object.fromEntries([...state.people].filter(([r]) => active.has(r)).map(([r,p]) => [r,p.id]));
            body.overrides = Object.fromEntries([...state.overrides].filter(([id]) => ids.has(id)));
            const manual = new Set();
            for (const report of state.layout.reports) {
                for (const block of report.blocks) {
                    if (block.type === "body") {
                        for (const part of Body.fields(block)) {
                            manual.add(correction(block.single_person ? block.role : part.role,part));
                        }
                    }
                    for (const field of block.fields || []) {
                        if (field.manual && field.enabled) manual.add(correction(block.role || signer(state, report, block), field));
                    }
                }
            }
            body.corrections = Object.fromEntries([...state.corrections].filter(([key]) => manual.has(key)));
        }
        return body;
    }
    function fieldFor(catalog, code, kind, format) {
        const formats = catalog.fields[code].formats;
        const fmt = format || Object.keys(formats)[0];
        const cases = formats[fmt].cases;
        const wanted = kind === "address" ? "dative" : "nominative";
        return {field:code, format:fmt, case:cases.includes(wanted) ? wanted : "", register:"keep", enabled:true};
    }
    return {start, blocks, addresses, split, same, signer, roles, nextRole, addBlock, addReport,
        move, remove, correction, clearRole, payload, fieldFor};
});
