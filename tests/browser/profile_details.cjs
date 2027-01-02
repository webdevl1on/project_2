// Weapons, appearance with photos, other facts and the new document types. Synthetic data only.
const assert=require('node:assert/strict'),fs=require('node:fs'),zlib=require('node:zlib');
/* A real decodable PNG of one colour, so the browser can prove the thumbnail was delivered. */
function png(size=64){
 const chunk=(type,data)=>{const body=Buffer.concat([Buffer.from(type),data]),out=Buffer.alloc(body.length+8);out.writeUInt32BE(data.length);body.copy(out,4);out.writeUInt32BE(zlib.crc32(body),body.length+4);return out;};
 const head=Buffer.alloc(13);head.writeUInt32BE(size);head.writeUInt32BE(size,4);head[8]=8;head[9]=2;
 const row=Buffer.concat([Buffer.from([0]),Buffer.alloc(size*3,150)]);
 return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),chunk('IHDR',head),chunk('IDAT',zlib.deflateSync(Buffer.concat(Array(size).fill(row)))),chunk('IEND',Buffer.alloc(0))]);
}
module.exports=async({context,base})=>{
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
 const shots=process.env.PROFILE_SHOTS;if(shots)fs.mkdirSync(shots,{recursive:true});
 const shot=async name=>{if(shots)await page.waitForTimeout(400);if(shots)await page.screenshot({path:`${shots}/${name}.png`,fullPage:true});};
 const panel=kind=>page.locator(`[data-additional-panel=${kind}]`),records=kind=>panel(kind).locator('[data-additional-record]');
 async function start(kind){await panel(kind).locator('[data-additional-new]').click();}
 async function save(kind){await panel(kind).getByRole('button',{name:'Зберегти',exact:true}).click();await panel(kind).locator('[data-additional-editor]').waitFor({state:'hidden'}).catch(async e=>{throw Error(kind+': '+await panel(kind).innerText()+e.message);});}
 const fill=async(kind,values)=>{for(const [name,value] of Object.entries(values))await panel(kind).locator(`[name=${name}]`).fill(value);};
 try{
  await context.request.get(base+'/auth/me');await page.setViewportSize({width:1280,height:900});
  await page.goto(base+'/person_full_info/3#assets');
  await panel('assets').getByText('Зараз нічого не видано.').waitFor();
  await start('assets');await panel('assets').getByRole('button',{name:'Зберегти',exact:true}).click();
  assert.equal(await panel('assets').locator('[data-additional-editor]').isVisible(),true);
  await fill('assets',{kind:'Автомат',number:'000123'});await panel('assets').locator('[data-exact-date-for=issued_on]').fill('01.10.2026');await save('assets');
  await start('assets');await fill('assets',{kind:'Оптика',number:'О-7'});await save('assets');
  await records('assets').filter({hasText:'000123'}).locator('summary').click();await records('assets').filter({hasText:'000123'}).getByRole('button',{name:'Редагувати'}).click();
  await panel('assets').locator('[data-exact-date-for=returned_on]').fill('31.10.2026');await save('assets');
  await panel('assets').getByText('Повернуто (історія)').waitFor();
  assert.match(await records('assets').nth(0).innerText(),/Оптика · № О-7 · на руках/);assert.match(await records('assets').nth(1).innerText(),/повернено 31\.10\.2026/);
  await shot('assets');
  console.log('PASS assets: kind and number are enough, returned item moves to history');

  await page.locator('#tab-appearance').click();await start('appearance');
  await fill('appearance',{height_cm:'180',weight_kg:'82.5',build:'Міцна',size_top:'52',shoe_size:'43',eye_color:'карі',general_description:'Перший рядок\nДругий рядок'});
  await panel('appearance').locator('[name=dominant_hand]').selectOption('left');await shot('appearance-form');await save('appearance');
  await panel('appearance').getByText('Вага, кг: 82,5').waitFor();
  assert.equal(await panel('appearance').locator('[data-additional-new]').isVisible(),false);assert.equal(await records('appearance').count(),1);
  await start('marks');await panel('marks').locator('[name=kind]').selectOption('tattoo');await fill('marks',{body_place:'Ліве передпліччя',description:'Тестовий малюнок'});
  await panel('marks').locator('[data-mark-photo-files]').setInputFiles([{name:'перше.png',mimeType:'image/png',buffer:png()},{name:'друге.png',mimeType:'image/png',buffer:png(32)},{name:'зайве.txt',mimeType:'text/plain',buffer:Buffer.from('ні')}]);
  await save('marks');await panel('marks').getByText('Запис збережено, але фото не додано: зайве.txt — Для фото підтримуються лише JPEG та PNG.').waitFor();
  await records('marks').locator('summary').click();const images=records('marks').locator('img');assert.equal(await images.count(),2);
  await page.waitForFunction(()=>[...document.querySelectorAll('.mark-photo img')].every(i=>i.complete&&i.naturalWidth>0));
  await shot('appearance');
  await records('marks').getByRole('button',{name:'Прибрати фото'}).first().click();await records('marks').getByRole('button',{name:'Повернути фото'}).waitFor();
  assert.match(await records('marks').locator('summary').innerText(),/фото: 1/);
  console.log('PASS appearance: one card, decimal weight, tattoo with two photos, failed file named, photo hidden');

  await page.locator('#tab-additional').click();
  for(const [kind,values] of [['vehicles',{brand:'Тестова марка',plate_number:'АА 0000 АА'}],['imei',{imei:'123456789012345'}],['languages',{language:'англійська'}],['religion',{religion:'Тест'}]]){await start(kind);await fill(kind,values);await save(kind);assert.equal(await records(kind).count(),1);}
  await start('additional');assert.equal(await panel('additional').locator('[name=personal_weapon]').inputValue(),'unknown');await fill('additional',{army_id:'ТЕСТ-1'});await save('additional');
  await panel('additional').locator('summary',{hasText:'Особиста зброя: невідомо'}).waitFor();
  await records('vehicles').locator('summary').click();await records('vehicles').getByRole('button',{name:'Прибрати запис'}).click();await panel('vehicles').getByText('Записів немає.').waitFor();
  await panel('vehicles').getByLabel('Показати прибрані записи').check();await records('vehicles').locator('summary').click();await records('vehicles').getByRole('button',{name:'Повернути до списку'}).click();
  await records('vehicles').filter({hasNotText:'Прибрано'}).waitFor();await shot('additional');
  await page.locator('#tab-family').click();await start('abroad');await panel('abroad').locator('[name=relatives_abroad]').selectOption('no');await save('abroad');await panel('abroad').locator('summary',{hasText:'Родичі за кордоном: немає'}).waitFor();
  console.log('PASS other facts: defaults, one record each, mistaken entry hidden and restored');

  await page.locator('#tab-documents').click();const docs=page.locator('[data-document-panel]'),form=docs.locator('[data-document-form]');
  await docs.locator('[data-document-new]').click();await form.locator('[name=type]').selectOption('reserve_plus');
  assert.deepEqual(await form.locator('[data-document-fields] > label > span:first-child').allTextContents(),['Дата оновлення','Додаткові відомості']);
  await form.locator('[data-exact-date-for=issued_date]').fill('31.10.2026');await docs.locator('[data-document-draft-files]').setInputFiles({name:'резерв.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7 synthetic')});
  await form.getByRole('button',{name:'Зберегти',exact:true}).click();await docs.locator('[data-document-editor]').waitFor({state:'hidden'});
  await docs.locator('summary').filter({hasText:/Резерв\+ .*Заповнено · Копії завантажені/}).waitFor();
  await docs.locator('[data-document-new]').click();await form.locator('[name=type]').selectOption('disability');await form.locator('[name=subtype]').selectOption('II група');await form.getByRole('button',{name:'Зберегти',exact:true}).click();await docs.locator('[data-document-editor]').waitFor({state:'hidden'});
  await docs.locator('[data-document-new]').click();await form.locator('[name=type]').selectOption('military');
  assert.deepEqual(await form.locator('[name=subtype] option').allTextContents(),['Не зазначено','Військовий квиток','Службове посвідчення','Довідка']);
  await form.locator('[name=subtype]').selectOption('Довідка');await shot('documents-form');await form.getByRole('button',{name:'Зберегти',exact:true}).click();await docs.locator('[data-document-editor]').waitFor({state:'hidden'});
  console.log('PASS documents: Резерв+ with a PDF, disability group, closed list of military kinds');
  await page.reload();await records('marks').first().waitFor({state:'attached'});assert.equal(await records('appearance').count(),1);
  await page.setViewportSize({width:390,height:800});await page.locator('#tab-appearance').click();await records('marks').locator('summary').click();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await shot('appearance-phone');
  assert.deepEqual(errors,[]);console.log('PASS reload and phone width');
 }finally{await page.close();}
};
