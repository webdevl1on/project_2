/* Additional profile records share editors/dates/audit, never personnel workflows. */
(() => {
 'use strict';
 const element=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
 const ANSWER='unknown';let identity=null;
 /* A dozen panels open together: one shared answer about the current session. */
 const session=request=>{if(!identity){identity=request('/auth/me');identity.catch(()=>{}).finally(()=>setTimeout(()=>{identity=null;},2000));}return identity;};
 const join=parts=>parts.filter(Boolean).join(' · ');
 for(const panel of document.querySelectorAll('[data-additional-panel]')){
  const kind=panel.dataset.additionalPanel,pid=panel.dataset.personId,url=`/persons/${pid}/profile-records/${kind}`;
  const form=panel.querySelector('form'),editor=panel.querySelector('[data-additional-editor]');
  let data,csrf='',editing=null,pending=false;
  const message=text=>{const node=panel.querySelector('[data-additional-message]');node.textContent=text;node.className=text?'alert alert-danger':'';if(text)node.focus();};
  async function request(path,body){const response=await fetch(path,{method:body===undefined?'GET':'POST',cache:'no-store',headers:body===undefined?{}:{...(body instanceof FormData?{}:{'Content-Type':'application/json'}),'X-CSRF-Token':csrf},body:body===undefined||body instanceof FormData?body:JSON.stringify(body)});let result;try{result=await response.json();}catch{throw Error('Не вдалося отримати відповідь сервера. Введені значення збережено.');}if(!response.ok)throw Error(result.detail||'Не вдалося зберегти запис.');return result;}
  function fields(){const target=panel.querySelector('[data-additional-fields]');if(target.children.length)return;
   for(const [key,label,type,options,required] of data.fields){
    const wrap=element('label',undefined,type==='textarea'?'col-12':'col-md-6'),input=element(type==='select'?'select':type==='textarea'?'textarea':'input',undefined,type==='select'?'form-select':'form-control');wrap.append(element('span',label));
    input.name=key;input.required=required;
    if(type==='select'){input.append(new Option(required?'Оберіть значення':'Не зазначено',''));for(const [value,title] of Object.entries(options))input.append(new Option(title,value));}
    else {if(type!=='textarea')input.type=type==='geo'?'text':type;if(type==='number'){Object.assign(input,options);input.inputMode='decimal';}else if(options)input.maxLength=options;}
    wrap.append(input);target.append(wrap);
    if(type==='geo')suggestions(wrap,input,key);
   }
   ProfileDates.enhance(target);
  }
  function open(row=null){ProfileUI.resetForm(form);editing=row;form.dataset.key=row?.id||'';form.dataset.revision=row?.revision||'';
   for(const [key,,type,options] of data.fields)form.elements.namedItem(key).value=row?.[key]??(!row&&type==='select'&&ANSWER in options?ANSWER:'');
   for(const input of form.querySelectorAll('[data-family-geo-id]'))input.value=row?.[input.name]??'';
   ProfileUI.openEditor(editor);message('');
  }
  function suggestions(wrap,input,key){
   const id=element('input');id.type='hidden';id.name=key+'_id';id.dataset.familyGeoId='';wrap.append(id);
   const list=element('div',undefined,'list-group');list.dataset.familySuggestions=key;wrap.append(list);wrap.classList.add('position-relative');
   const levels=['country','region','district','community','settlement','street'];
   const state=GeoSuggest.attach({input,list,kind:key,separator:' · ',
    parent:()=>levels.slice(0,levels.indexOf(key)).reverse().map(name=>form.elements.namedItem(name+'_id')?.value).find(Boolean),
    pick:item=>{input.value=item.name;id.value=item.id;},
    failed:()=>list.replaceChildren(element('small','Довідник недоступний; ручне введення дозволено.'))});
   input.addEventListener('input',()=>{id.value='';state.changed();});
   form.addEventListener('profile:reset',()=>state.cancel());
  }
  const choice=(row,key)=>data.fields.find(f=>f[0]===key)[3][row[key]];
  const summaries={
   education:row=>[choice(row,'level_code'),row.institution,[ProfileDates.format(row.started_on),ProfileDates.format(row.ended_on)].filter(Boolean).join(' — ')],
   family:row=>[choice(row,'kinship'),row.full_name,ProfileDates.format(row.birth_on)],
   directives:row=>['Розпорядження'+(row.number?' №'+row.number:''),ProfileDates.format(row.issued_on)],
   assets:row=>[row.kind,'№ '+row.number,row.issued_on&&'видано '+ProfileDates.format(row.issued_on),row.returned_on?'повернено '+ProfileDates.format(row.returned_on):'на руках'],
   vehicles:row=>[row.brand,row.plate_number],imei:row=>[row.imei,row.note],languages:row=>[row.language,choice(row,'level')],
   additional:row=>[row.army_id&&'Армія+ '+row.army_id,'Особиста зброя: '+choice(row,'personal_weapon').toLocaleLowerCase('uk')],
   abroad:row=>['Родичі за кордоном: '+choice(row,'relatives_abroad').toLocaleLowerCase('uk')],religion:row=>[row.religion||'Не зазначено'],
   appearance:row=>[row.height_cm&&`зріст ${number(row.height_cm)} см`,row.weight_kg&&`вага ${number(row.weight_kg)} кг`,row.build,row.measured_on&&'виміряно '+ProfileDates.format(row.measured_on)],
   marks:row=>[choice(row,'kind'),row.body_place,row.photos.some(p=>!p.removed)&&`фото: ${row.photos.filter(p=>!p.removed).length}`],
  };
  function number(value){return String(value).replace('.',',');}
  const summary=row=>(row.is_removed?'Прибрано · ':'')+(join(summaries[kind](row))||data.title);
  function button(text,fn){const node=element('button',text,'btn btn-sm btn-outline-secondary me-2');node.type='button';node.addEventListener('click',async()=>{node.disabled=true;message('');try{await fn();}catch(error){message(error.message);}finally{node.disabled=false;}});return node;}
  function photos(row){const grid=element('div',undefined,'mark-photos');
   for(const photo of row.photos){const box=element('figure',undefined,'mark-photo'+(photo.removed?' is-removed':'')),link=element('a'),image=element('img');link.href=image.src=`${url}/photos/${photo.id}`;link.target='_blank';link.rel='noopener';image.loading='lazy';image.alt=photo.name;link.append(image);box.append(link);
    if(data.can_edit&&!row.is_removed)box.append(button(photo.removed?'Повернути фото':'Прибрати фото',async()=>{if(!photo.removed&&!confirm('Прибрати це фото? Воно залишиться в історії змін.'))return;await request(`${url}/photos/${photo.id}/removed`,{revision:photo.revision,removed:!photo.removed});await load();ProfileUI.toast('Зміни збережено');}));grid.append(box);}
   return grid;
  }
  function recordCard(row){const card=element('details',undefined,'profile-record-card border rounded p-2 mb-2');card.dataset.additionalRecord=String(row.id);card.append(element('summary',summary(row)));
   for(const [key,label,type,options] of data.fields){let value=row[key];if(value===null||value===undefined||value==='')continue;if(type==='date')value=ProfileDates.format(value);if(type==='select')value=options[value]||value;if(type==='number')value=number(value);card.append(element('p',`${label}: ${value}`,'mb-1 text-break'+(type==='textarea'&&kind!=='family'?' profile-multiline':'')));}
   if(kind==='family')card.append(element('p',`Перевірка адреси: ${{matched:'підтверджено довідником',mismatch:'розбіжність із довідником — текст збережено',unknown:'не підтверджено довідником'}[row.validation_status]}`,'small text-secondary'));
   if(kind==='marks'&&row.photos.length)card.append(photos(row));
   if(data.can_edit){
    if(!row.is_removed)card.append(button('Редагувати',()=>open(row)));
    if(data.removable)card.append(button(row.is_removed?'Повернути до списку':'Прибрати запис',async()=>{if(!row.is_removed&&!confirm('Прибрати помилковий запис? Він залишиться в історії, його можна повернути.'))return;await request(`${url}/${row.id}/removed`,{revision:row.revision,removed:!row.is_removed});await load();ProfileUI.toast('Зміни збережено');}));
   }
   return card;
  }
  function render(){fields();const list=panel.querySelector('[data-additional-list]'),expanded=new Set([...list.querySelectorAll('[open]')].map(n=>n.dataset.additionalRecord));list.replaceChildren();
   const create=panel.querySelector('[data-additional-new]');create.hidden=!data.can_edit||data.single&&data.records.length>0;if(data.single)create.textContent='Заповнити';
   panel.querySelector('[data-additional-removed-toggle]').hidden=!data.records.some(row=>row.is_removed);
   const shown=data.records.filter(row=>!row.is_removed||panel.querySelector('[data-additional-removed]').checked),returned=kind==='assets'?shown.filter(row=>row.returned_on):[];
   const add=row=>{const card=recordCard(row);card.open=data.single||expanded.has(String(row.id));list.append(card);};
   shown.filter(row=>!returned.includes(row)).forEach(add);
   if(!list.children.length)list.append(element('p',data.single?'Ще не заповнено.':kind==='assets'?'Зараз нічого не видано.':'Записів немає.','text-secondary'));
   if(returned.length){list.append(element('h3','Повернуто (історія)','h6 mt-3'));returned.forEach(add);}
   panel.querySelector('[data-additional-audit]').replaceChildren(...data.audit.map(row=>element('p',`${ProfileDates.stamp(row.occurred_at)} · Користувач №${row.actor_id} · ${row.operation} · ${JSON.stringify(ProfileDates.display(row.changes))}`,'small text-break')));
   panel.dispatchEvent(new CustomEvent('profile:records-loaded',{bubbles:true}));
  }
  async function uploadPhotos(id){const input=form.querySelector('[data-mark-photo-files]'),failed=[];
   for(const file of input?.files||[]){const body=new FormData();body.set('file',file);try{await request(`${url}/${id}/photos`,body);}catch(error){failed.push(`${file.name} — ${error.message}`);}}
   return failed.join(' ');
  }
  async function load(){data=await request(url);render();}
  async function connect(){try{const me=await session(request);csrf=me.csrf_token;await load();panel.querySelector('[data-additional-auth]').hidden=true;panel.querySelector('[data-additional-content]').hidden=false;}catch(error){message(error.message);panel.querySelector('[data-additional-auth]').hidden=false;}}
  panel.querySelector('[data-additional-new]').addEventListener('click',()=>open());
  panel.querySelector('[data-additional-cancel]').addEventListener('click',()=>{ProfileUI.resetForm(form);ProfileUI.closeEditor(editor);editing=null;message('');});
  panel.querySelector('[data-additional-removed]').addEventListener('change',render);
  panel.querySelector('[data-additional-reload]').addEventListener('click',connect);
  form.addEventListener('submit',async event=>{event.preventDefault();if(pending)return;pending=true;const button=form.querySelector('button:not([type])');button.disabled=true;message('');
   try{const updating=!!editing,values=Object.fromEntries(data.fields.map(([key])=>[key,form.elements.namedItem(key).value||null]));
    for(const input of form.querySelectorAll('[data-family-geo-id]'))values[input.name]=input.value||null;
    const result=await request(url+(editing?'/'+editing.id:''),{fields:values,revision:editing?.revision});const failed=await uploadPhotos(result.id);await load();ProfileUI.finishRecord(editor,form,updating);editing=null;
    if(failed){message('Запис збережено, але фото не додано: '+failed);return;}
    const notice=panel.querySelector('[data-additional-message]');notice.textContent=(result.warnings||[]).join(' ');notice.className=notice.textContent?'alert alert-warning':'';
   }catch(error){message(error.message);ProfileUI.openEditor(editor);}finally{pending=false;button.disabled=false;}
  });
  document.querySelector('#tab-'+panel.closest('.tab-pane')?.id)?.addEventListener('shown.bs.tab',connect);connect();
 }
})();
