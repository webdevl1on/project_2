/* Missing dictionary words: cells pasted from Excel and one JSON field instead of thousands of inputs. */
(() => {
    "use strict";
    const form = document.querySelector("[data-words]");
    if (!form) return;
    const rows = [...form.querySelectorAll("tr[data-base]")];
    const inputs = row => [...row.querySelectorAll("[data-case]")];
    const problem = form.querySelector("[data-words-problem]");

    form.addEventListener("paste", event => {
        const text = event.clipboardData.getData("text/plain").replace(/\r?\n$/, "");
        if (!event.target.matches("[data-case]") || !/[\t\n]/.test(text)) return;
        event.preventDefault();
        const top = rows.indexOf(event.target.closest("tr")), left = inputs(rows[top]).indexOf(event.target);
        text.split(/\r?\n/).forEach((line, y) => line.split("\t").forEach((value, x) => {
            const input = rows[top + y] && inputs(rows[top + y])[left + x];
            if (input) input.value = value.trim();
        }));
    });
    form.addEventListener("submit", event => {
        if (event.submitter && event.submitter.matches("[data-words-file]")) return;
        const started = rows.filter(row => inputs(row).some(input => input.value.trim()));
        const empty = started.flatMap(inputs).find(input => !input.value.trim());
        problem.hidden = !empty && started.length > 0;
        if (!problem.hidden) {
            event.preventDefault();
            problem.textContent = empty ? `Заповніть усі відмінки: ${empty.closest("tr").dataset.base}.` : "Заповніть відмінки хоча б одного слова.";
            (empty || inputs(rows[0])[0]).focus();
            return;
        }
        form.elements.words.value = JSON.stringify(started.map(row => ({
            kind: row.dataset.kind, sex: row.dataset.sex, base: row.dataset.base,
            forms: Object.fromEntries(inputs(row).map(input => [input.dataset.case, input.value.trim()])),
        })));
    });
})();
