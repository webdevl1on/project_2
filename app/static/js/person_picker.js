/* Search/display only; availability is supplied by the server, writes revalidate. */
(() => {
    'use strict';
    // Large tables keep one copy of the list; every picker clones it when it is first opened.
    const list=document.querySelector('template[data-people-list]');
    const shared=list?Array.from(list.content.querySelectorAll('[data-person-option]')):[];
    const byId=new Map(shared.map(option=>[option.dataset.personOption,option]));
    document.querySelectorAll('[data-person-picker]').forEach(root => {
        const search=root.querySelector('.person-search'),value=root.querySelector('[data-person-value]');
        const label=root.querySelector('[data-person-label]'),lazy=root.hasAttribute('data-people-shared');
        let options=Array.from(root.querySelectorAll('[data-person-option]')),filled=!lazy;
        const find=id=>options.find(option=>option.dataset.personOption===id)||(lazy?byId.get(id):null);
        const show=option=>{label.textContent=option.dataset.personName || '— Звільнити посаду —';};
        const bind=option=>option.addEventListener('click',()=>{
            value.value=option.dataset.personOption;show(option);
            bootstrap.Dropdown.getOrCreateInstance(label).hide();
            root.dispatchEvent(new CustomEvent('personpicked',{bubbles:true,detail:{positionId:option.dataset.personPosition || ''}}));
        });
        const filter=()=>{
            const query=search.value.trim().toLocaleLowerCase('uk');let count=0;
            options.forEach(option=>{option.hidden=Boolean(option.dataset.personOption)&&!option.dataset.personSearch.toLocaleLowerCase('uk').includes(query);if(!option.hidden&&option.dataset.personOption)count++;});
            root.querySelector('[data-person-no-results]').hidden=Boolean(count);
        };
        function fill(){
            if(filled)return;filled=true;
            const copies=shared.map(option=>document.importNode(option,true));
            copies.forEach(bind);root.querySelector('.person-picker-options').append(...copies);options=options.concat(copies);filter();
        }
        options.forEach(bind);
        if(!lazy){const initial=find(value.value);if(initial)show(initial);}
        root.addEventListener('show.bs.dropdown',fill);
        value.form?.addEventListener('reset',()=>queueMicrotask(()=>{
            const original=find(value.value);if(original)show(original);
            search.value='';filter();
        }));
        search.addEventListener('input',()=>{fill();filter();});
    });
    document.addEventListener('toggle',event=>{
        if(!event.target.open)return;
        event.target.querySelectorAll?.('select[data-people-select]').forEach(select=>{
            if(select.dataset.filled)return;select.dataset.filled='1';
            select.append(...shared.map(option=>new Option(option.dataset.personText,option.dataset.personOption)));
        });
    },true);
})();
