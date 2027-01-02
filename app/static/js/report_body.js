/* Selection offsets are DOM UTF-16 offsets. A field and a paragraph break
   each take one position. Never read field identity from editable HTML. */
(function (root, factory) {
    if (typeof module !== "undefined") module.exports = factory();
    else root.ReportBody = factory();
})(globalThis, () => {
    "use strict";

    function units(paragraphs) {
        const out = [];
        paragraphs.forEach((paragraph, i) => {
            if (i) out.push("\n");
            for (const part of paragraph) {
                if (part.type === "text") out.push(...part.text.split(""));
                else out.push(part);
            }
        });
        return out;
    }
    function paragraphs(items) {
        const rows = [[]];
        let text = "";
        function flush() {
            if (text) rows.at(-1).push({type:"text", text});
            text = "";
        }
        for (const item of items) {
            if (typeof item === "string" && item !== "\n") text += item;
            else {
                flush();
                if (item === "\n") rows.push([]);
                else rows.at(-1).push(item);
            }
        }
        flush();
        return rows;
    }
    function replace(block, start, end, value) {
        const before = units(block.paragraphs);
        const insert = typeof value === "string"
            ? value.replace(/\r\n?/g,"\n").replace(/\t/g,"    ").split("") : [value];
        const items = before.slice(0,start).concat(insert,before.slice(end));
        return {paragraphs:paragraphs(items), cursor:start+insert.length};
    }
    function fields(block) {
        return block.paragraphs.flat().filter(p => p.type === "field");
    }
    function references(block) {
        return new Set(fields(block).map(field => block.single_person ? block.role : field.role));
    }
    function assign(block, single, role) {
        for (const field of fields(block)) {
            if (single) delete field.role;
            else if (block.single_person) field.role = block.role;
        }
        block.single_person = single;
        if (single) block.role = role;
        else delete block.role;
    }
    function createField(catalog, code, format, previous) {
        const formats = catalog.fields[code].formats;
        // Jinja sorts JSON keys, so "caps" can precede "full" for a full name.
        const fmt = format || (formats.full ? "full" : Object.keys(formats)[0]);
        const {cases, registers} = formats[fmt];
        return {
            type:"field",field:code,format:fmt,
            case:cases.includes(previous?.case) ? previous.case : cases[0] || "",
            register:registers.includes(previous?.register) ? previous.register : "keep"
        };
    }
    function bodyRoles(layout) {
        const roles = new Set(layout.reports.map(r => r.author));
        for (const report of layout.reports) {
            for (const block of report.blocks) {
                if (block.type !== "body") continue;
                if (block.single_person) roles.add(block.role);
                else for (const role of references(block)) roles.add(role);
            }
        }
        return [...roles];
    }
    function inUse(layout, role) {
        return layout.reports.some(report => report.author === role || report.blocks.some(block =>
            (block.type === "body" && references(block).has(role)) ||
            (block.type === "signature" && block.source.role === role)));
    }
    return {units, paragraphs, replace, fields, references, assign, createField, bodyRoles, inUse};
});
