/* Dictionary suggestions for every address field: one list, one cache, one keyboard.
   ↓↑ choose, Enter and Tab insert, Esc closes. Typed text stays valid without a dictionary match. */
((root, factory) => {
    const api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.GeoSuggest = api;
})(globalThis, () => {
    'use strict';
    const DELAY = 120, LIMIT = 300, cache = new Map();
    const normal = value => String(value || '').normalize('NFC').toLocaleLowerCase('uk').trim().split(/\s+/).join(' ');
    /* What Tab and Enter insert: the highlighted row; else the only exact name; else the first row.
       Several places with exactly this name are never guessed between. */
    function choice(results, active, query) {
        if (active >= 0) return results[active] || null;
        const exact = results.filter(item => normal(item.name) === normal(query));
        if (exact.length) return exact.length === 1 ? exact[0] : null;
        return results[0] || null;
    }
    async function lookup(params) {
        const key = new URLSearchParams(params).toString();
        if (cache.has(key)) return cache.get(key);
        const response = await fetch('/geography/search?' + key);
        if (!response.ok) throw new Error('lookup');
        const results = await response.json();
        if (cache.size >= LIMIT) cache.delete(cache.keys().next().value);
        cache.set(key, results); return results;
    }
    let sequence = 0;
    function attach({input, list, kind, parent, pick, failed, separator = ' — '}) {
        let timer, generation = 0, results = [], active = -1;
        const id = list.id || `geo-suggestions-${++sequence}`;
        list.id = id; list.classList.add('geo-suggestions'); list.setAttribute('role', 'listbox'); list.setAttribute('aria-label', 'Підказки довідника');
        input.autocomplete = 'off'; input.setAttribute('role', 'combobox'); input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-controls', id); input.setAttribute('aria-expanded', 'false');
        function close() {
            results = []; active = -1; list.replaceChildren();
            input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant');
        }
        function cancel() { clearTimeout(timer); generation++; close(); }
        function mark(index) {
            active = index;
            [...list.children].forEach((node, position) => {
                const on = position === index;
                node.classList.toggle('active', on); node.setAttribute('aria-selected', String(on));
                if (on) { input.setAttribute('aria-activedescendant', node.id); node.scrollIntoView({block: 'nearest'}); }
            });
        }
        function take(item) { cancel(); pick(item); }
        function show(items) {
            close(); results = items;
            items.forEach((item, index) => {
                const row = document.createElement('button');
                row.type = 'button'; row.tabIndex = -1; row.id = `${id}-${index}`; row.setAttribute('role', 'option'); row.setAttribute('aria-selected', 'false');
                row.className = 'list-group-item list-group-item-action';
                row.textContent = [item.name, item.context].filter(Boolean).join(separator);
                row.addEventListener('mousedown', event => event.preventDefault()); // Keep the field focused.
                row.addEventListener('click', () => take(item));
                list.append(row);
            });
            input.setAttribute('aria-expanded', String(items.length > 0));
        }
        function changed() {
            cancel();
            const query = input.value.trim(), token = generation;
            if (query.length < 2) return;
            timer = setTimeout(async () => {
                const params = {kind, q: query}, above = parent?.();
                if (above) params.parent_id = above;
                try {
                    const items = await lookup(params);
                    if (token !== generation || !input.isConnected || document.activeElement !== input) return;
                    show(items);
                } catch { if (token === generation) failed?.(); }
            }, DELAY);
        }
        input.addEventListener('keydown', event => {
            if (!results.length || event.isComposing || event.ctrlKey || event.altKey || event.metaKey) return;
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                const step = event.key === 'ArrowDown' ? 1 : -1;
                mark(active < 0 ? (step > 0 ? 0 : results.length - 1) : (active + step + results.length) % results.length);
            } else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); cancel(); }
            else if (event.key === 'Enter' || (event.key === 'Tab' && !event.shiftKey)) {
                const item = choice(results, active, input.value);
                if (event.key === 'Enter') event.preventDefault(); // Never submits while suggestions are open.
                if (item) take(item); else if (event.key === 'Tab') cancel();
            }
        });
        input.addEventListener('blur', cancel);
        return {changed, cancel};
    }
    return {attach, choice};
});
