/* Geometry and the read-only rendering of server paragraphs. */
window.reportPreview = function (openBlock) {
    "use strict";
    const byId = id => document.getElementById(id);
    const split = byId("rs-split"), divider = byId("rs-divider");
    const paper = byId("rs-paper"), viewport = byId("rs-scroll");
    const panels = document.querySelectorAll("button[data-panel]");
    let fit = true, scale = 1;
    const pageWidth = 210 * 96 / 25.4;

    function resize() {
        if (!viewport.clientWidth) return;
        const css = getComputedStyle(viewport);
        const width = viewport.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
        if (fit) scale = (width - 1) / pageWidth;
        paper.style.zoom = scale;
        byId("rs-zoom").textContent = Math.round(scale * 100) + "%";
        byId("rs-fit").setAttribute("aria-pressed", String(fit));
    }
    function panel(name) {
        split.dataset.panel = name;
        for (const button of panels) button.setAttribute("aria-pressed", String(button.dataset.panel === name));
        resize();
    }
    for (const button of panels) button.onclick = () => panel(button.dataset.panel);
    new ResizeObserver(resize).observe(viewport);
    byId("rs-fit").onclick = () => { fit = true; resize(); };
    for (const [id, step] of [["rs-minus",-0.1],["rs-plus",0.1]]) {
        byId(id).onclick = () => {
            fit = false;
            scale = Math.max(0.2, Math.min(3, scale + step));
            resize();
        };
    }

    function changeSplit(value) {
        const percent = ReportState.split(value);
        divider.setAttribute("aria-valuenow", percent);
        split.style.setProperty("--rs-left", percent + "%");
    }
    divider.onpointerdown = event => {
        if (event.button !== 0) return;
        divider.setPointerCapture(event.pointerId);
        divider.classList.add("rs-dragging");
    };
    divider.onpointermove = event => {
        if (!divider.hasPointerCapture(event.pointerId)) return;
        const rect = split.getBoundingClientRect();
        changeSplit(100 * (event.clientX - rect.left) / rect.width);
    };
    divider.onlostpointercapture = () => divider.classList.remove("rs-dragging");
    divider.ondblclick = () => changeSplit(50);
    divider.onkeydown = event => {
        const current = Number(divider.getAttribute("aria-valuenow"));
        const keys = {ArrowLeft:current-2, ArrowRight:current+2, Home:30, End:70};
        if (!Object.hasOwn(keys, event.key)) return;
        event.preventDefault();
        changeSplit(keys[event.key]);
    };

    function highlight(id) {
        for (const block of paper.children) {
            block.classList.toggle("rs-highlight", Boolean(id) && block.dataset.target === id && !block.classList.contains("rs-title-link"));
        }
    }
    function highlightField(id,slot) {
        for (const section of paper.children) {
            if (section.dataset.target !== id) continue;
            for (const field of section.querySelectorAll("[data-slot]")) {
                field.classList.toggle("rb-current",field.dataset.slot === slot);
            }
        }
    }
    function draw(reports, active) {
        const content = document.createDocumentFragment();
        for (const report of reports) {
            for (const block of report.blocks) {
                const container = document.createElement("div");
                const target = block.id || (block.type === "title" && report.blocks.find(b => b.type === "body")?.id);
                if (target) {
                    container.dataset.target = target;
                    if (!block.id) container.classList.add("rs-title-link");
                    container.tabIndex = 0;
                    container.setAttribute("role", "button");
                    const activate = event => openBlock(target,paper.hasAttribute("aria-busy") ? undefined : event.target.dataset.slot);
                    container.onclick = activate;
                    container.onkeydown = event => {
                        if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            activate(event);
                        }
                    };
                }
                if (block.type === "approval") {
                    container.className = "rs-placeholder";
                    container.textContent = "Місце для погоджувачів";
                }
                for (const line of block.lines) {
                    const p = document.createElement("p");
                    p.className = line.style;
                    for (const part of line.fragments) {
                        if (part.type === "text") {
                            if (line.style !== "ReportRankName") p.append(part.value);
                        } else {
                            const field = document.createElement("span");
                            field.textContent = part.value;
                            field.dataset.slot = part.slot;
                            if (block.type === "body") {
                                field.tabIndex = 0;
                                field.title = part.label;
                            }
                            if (part.missing) field.className = "rs-missing";
                            p.append(field);
                        }
                    }
                    container.append(p);
                }
                content.append(container);
            }
        }
        paper.replaceChildren(content);
        highlight(active);
        resize();
    }
    return {draw, panel, highlight, highlightField};
};
