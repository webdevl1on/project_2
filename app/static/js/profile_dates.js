/* Exact calendar dates at the UI boundary; original named controls remain ISO. */
((root,factory)=>{
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 else{root.ProfileDates=api;const selector=document.currentScript?.dataset.dateScope,scopes=selector?[...document.querySelectorAll(selector)]:[document];for(const scope of scopes){api.enhance(scope);new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)if(n.nodeType===1)api.enhance(n);}).observe(scope===document?document.body:scope,{childList:true,subtree:true});}}
})(globalThis,()=>{
 'use strict';
 function valid(day,month,year){const leap=year%4===0&&(year%100!==0||year%400===0);return year>=1&&year<=9999&&month>=1&&month<=12&&day>=1&&day<=[31,leap?29:28,31,30,31,30,31,31,30,31,30,31][month-1];}
 function parse(value){if(!value)return '';const m=/^(\d{2})\.(\d{2})\.(\d{4})$/.exec(value);if(!m||!valid(+m[1],+m[2],+m[3]))throw Error('Введіть коректну повну дату ДД.ММ.РРРР.');return `${m[3]}-${m[2]}-${m[1]}`;}
 function format(value){if(!value)return '';const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(value);if(!m||!valid(+m[3],+m[2],+m[1]))return String(value);return `${m[3]}.${m[2]}.${m[1]}`;}
 function display(value){if(Array.isArray(value))return value.map(display);if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,display(v)]));return typeof value==='string'?format(value):value;}
 function mask(value){const digits=String(value).replace(/\D/g,'').slice(0,8);return digits.slice(0,2)+(digits.length>=2?'.':'')+digits.slice(2,4)+(digits.length>=4?'.':'')+digits.slice(4);}
 function caretForDigits(value,count,skipSeparator=true){let position=0,seen=0;while(position<value.length&&seen<count){if(/\d/.test(value[position]))seen++;position++;}if(skipSeparator&&value[position]==='.')position++;return position;}
 /* Server UTC timestamps: ДД.ММ.РРРР ГГ:ХХ UTC, independent of the browser language. */
 function stamp(value){const m=/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(value||'');return m?`${format(m[1])} ${m[2]} UTC`:format(value);}
 let sequence=0;
 function enhance(scope){
  globalThis.TableDates?.initialiseDateInputs?.(scope);
  const inputs=[...(scope.matches?.('input[type=date]')?[scope]:[]),...scope.querySelectorAll('input[type=date]:not([data-date-calendar])')];
  for(const canonical of inputs){
   if(canonical.dataset.dateCalendar!==undefined||canonical.dataset.exactDateCanonical!==undefined)continue;
   const text=document.createElement('input'),button=document.createElement('button'),calendar=document.createElement('input'),wrapper=document.createElement('span');
   wrapper.className='profile-exact-date d-flex gap-1 align-items-center position-relative';canonical.before(wrapper);wrapper.append(canonical,text,button,calendar);
   text.type='text';text.className=canonical.className||'form-control';text.placeholder='ДД.ММ.РРРР';text.inputMode='numeric';text.autocomplete='off';text.dataset.exactDateFor=canonical.name;
   const id=canonical.id||`profile-date-${++sequence}`;text.id=id+'-display';
   for(const label of document.querySelectorAll('label[for]'))if(label.htmlFor===canonical.id&&canonical.id)label.htmlFor=text.id;
   const label=canonical.getAttribute('aria-label');text.setAttribute('aria-label',label||canonical.closest('label')?.textContent.trim()||'Дата ДД.ММ.РРРР');
   button.type='button';button.className='btn btn-outline-secondary';button.textContent='▦';button.setAttribute('aria-label','Вибрати дату в календарі');button.title='Вибрати дату в календарі';
   calendar.type='date';calendar.dataset.dateCalendar='';calendar.tabIndex=-1;calendar.setAttribute('aria-label','Календар');calendar.style.cssText='position:absolute;width:1px;height:1px;opacity:0;right:0;bottom:0;';
   canonical.dataset.exactDateCanonical='';canonical.type='hidden';
   const descriptor=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');
   const sync=()=>{text.value=format(descriptor.get.call(canonical));text.required=canonical.required;text.disabled=canonical.disabled;text.readOnly=canonical.readOnly;button.disabled=canonical.disabled||canonical.readOnly;text.setCustomValidity('');calendar.value=descriptor.get.call(canonical);calendar.min=canonical.min;calendar.max=canonical.max;};
   Object.defineProperty(canonical,'value',{configurable:true,get(){return descriptor.get.call(this);},set(value){descriptor.set.call(this,value??'');sync();}});
   function entered(event){
    const digitsBefore=text.value.slice(0,text.selectionStart).replace(/\D/g,'').length;
    text.value=mask(text.value);
    const caret=caretForDigits(text.value,Math.min(8,digitsBefore),!event?.inputType?.startsWith('delete'));
    try{
     if(text.value&&text.value.replace(/\D/g,'').length<8)throw Error('Завершіть введення дати у форматі ДД.ММ.РРРР.');
     const iso=parse(text.value);if(iso&&((canonical.min&&iso<canonical.min)||(canonical.max&&iso>canonical.max)))throw Error('Дата поза дозволеним діапазоном.');
     descriptor.set.call(canonical,iso);text.setCustomValidity('');calendar.value=iso;
    }catch(error){descriptor.set.call(canonical,'');calendar.value='';text.setCustomValidity(error.message);}
    canonical.dispatchEvent(new Event('input',{bubbles:true}));canonical.dispatchEvent(new Event('change',{bubbles:true}));
    text.setSelectionRange(caret,caret);
   }
   text.addEventListener('beforeinput',event=>{
    const start=text.selectionStart,end=text.selectionEnd;if(start!==end)return;
    // Deleting an automatic separator also deletes the adjacent digit, avoiding a stuck caret.
    if(event.inputType==='deleteContentBackward'&&start>0&&text.value[start-1]==='.'){
     event.preventDefault();text.setRangeText('',Math.max(0,start-2),start,'start');text.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:event.inputType}));
    }else if(event.inputType==='deleteContentForward'&&text.value[start]==='.'){
     event.preventDefault();text.setRangeText('',start,Math.min(text.value.length,start+2),'start');text.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:event.inputType}));
    }
   });
   text.addEventListener('input',entered);
   button.addEventListener('click',()=>{calendar.value=canonical.value;if(calendar.showPicker)calendar.showPicker();else{calendar.style.cssText='';calendar.focus();}});
   calendar.addEventListener('change',()=>{canonical.value=calendar.value;canonical.dispatchEvent(new Event('input',{bubbles:true}));canonical.dispatchEvent(new Event('change',{bubbles:true}));});
   canonical.addEventListener('change',()=>{if(text.validationMessage==='')sync();});
   canonical.form?.addEventListener('reset',()=>setTimeout(sync,0));canonical.form?.addEventListener('profile:reset',sync);
   canonical.focus=options=>text.focus(options);
   new MutationObserver(()=>{text.required=canonical.required;text.disabled=canonical.disabled;text.readOnly=canonical.readOnly;button.disabled=canonical.disabled||canonical.readOnly;}).observe(canonical,{attributes:true,attributeFilter:['required','disabled','readonly','min','max']});sync();
  }
 }
 return {parse,format,stamp,display,valid,mask,caretForDigits,enhance};
});
