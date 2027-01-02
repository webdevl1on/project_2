/* Template, problem file, review and save of synthetic people. */
const assert=require('node:assert/strict'),{execFileSync}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
module.exports=async({context,base})=>{
 const page=await context.newPage(),dir=fs.mkdtempSync(path.join(os.tmpdir(),'people-')),errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 const fill=(name,rows)=>{const target=path.join(dir,name);execFileSync(process.env.PYTHON||'python',['-c',
  'import sys,json\nfrom openpyxl import load_workbook\nb=load_workbook(sys.argv[1]);s=b["Люди"];r=b["Звання"]["A2"].value;k=[c.value for c in s[1]]\nfor x in json.loads(sys.argv[3]):\n    x={"rank":r,"name":"Тест","sex":"ч",**x}\n    s.append([x.get(n) for n in k])\nb.save(sys.argv[2])',
  path.join(dir,'people.xlsx'),target,JSON.stringify(rows)]);return target;};
 const upload=async file=>{await page.setInputFiles('#file',file);await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Перевірити'}).click()]);};
 try{
  await page.goto(base+'/persons');await page.getByRole('link',{name:'Імпорт з Excel'}).click();await page.waitForURL('**/admin/people-import');
  const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('link',{name:'Завантажити шаблон'}).click()]);
  await download.saveAs(path.join(dir,'people.xlsx'));
  await upload(fill('bad.xlsx',[{surname:'Браузеренко',birth_date:'31.02.1990'}]));
  assert.match(await page.locator('.alert-danger').innerText(),/Рядок 4: Дата народження/);assert.equal(await page.getByRole('button',{name:'Зберегти',exact:true}).count(),0);
  await page.getByRole('link',{name:'Завантажити виправлений файл'}).click();
  await upload(fill('good.xlsx',[
   {surname:'Браузеренко',patronymic:'Зразкович',sex:null,birth_date:'01.02.1990',personal_number:'А-1',rank_order_number:'5',rank_order_date:'2024',
    phone_1:'0500000001',passport_type:'книжечка',passport_series:'АА',passport_number:'000001',asset_1_kind:'автомат',asset_1_number:'0001',imei_1:'12',eye_color:'карі'},
   {surname:'Браузеренко'}]));
  assert.equal(await page.locator('[data-count=new]').innerText(),'1');assert.equal(await page.locator('[data-count=possible]').innerText(),'1');
  // One incomplete word stays on the page; cells pasted from Excel fill the whole row.
  const word=page.locator('tr[data-base="Браузеренко"]'),first=word.locator('[data-case=genitive]');
  await first.fill('Браузеренка');await page.getByRole('button',{name:'Зберегти слова в довідник'}).click();
  assert.match(await page.locator('[data-words-problem]').innerText(),/Браузеренко/);
  await first.evaluate(input=>{const data=new DataTransfer();data.setData('text/plain','Браузеренка\tБраузеренкові\tБраузеренка\tБраузеренком\tБраузеренкові\tБраузеренку\n');
   input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));});
  assert.equal(await word.locator('[data-case=vocative]').inputValue(),'Браузеренку');
  for(const width of [390,1440]){await page.setViewportSize({width,height:900});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   if(process.env.IMPORT_SHOTS)await page.screenshot({path:`${process.env.IMPORT_SHOTS}/import-${width}.png`,fullPage:true});}
  const [words]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:'Завантажити список в Excel'}).click()]);assert.equal(words.suggestedFilename(),'missing_names.xlsx');
  await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Зберегти слова в довідник'}).click()]);
  assert.equal(await page.locator('tr[data-base="Браузеренко"]').count(),0);assert.match(await page.locator('.alert-success').innerText(),/довідника: 1/);
  assert.match(await page.locator('tr[data-row="4"]').innerText(),/ІМЕІ 1: потрібно рівно 15 цифр/);
  await page.locator('[name=accept_sex]').check();await page.locator('[name=accept_skipped]').check();
  await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Зберегти',exact:true}).click()]);
  assert.match(await page.locator('.alert-success').innerText(),/Додано людей: 1. Доповнено: 0. Без змін: 1/);
  await upload(fill('more.xlsx',[{surname:'Браузеренко',patronymic:'Зразкович',birth_date:'01.02.1990',phone_2:'0670000002',eye_color:'сірі'}]));
  assert.equal(await page.locator('[data-count=fill]').innerText(),'1');
  assert.match(await page.locator('tr[data-row="4"]').innerText(),/Телефон додатковий: 0670000002[\s\S]*у програмі «карі», у файлі «сірі»/);
  if(process.env.IMPORT_SHOTS)await page.screenshot({path:`${process.env.IMPORT_SHOTS}/import-fill.png`,fullPage:true});
  await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Зберегти',exact:true}).click()]);
  assert.match(await page.locator('.alert-success').innerText(),/Додано людей: 0. Доповнено: 1/);
  await page.goto(base+'/persons');assert.equal(await page.getByText('Браузеренко').count()>0,true);assert.deepEqual(errors,[]);
  console.log('PASS people import: template, row errors, dictionary words, consents, saved, known person filled');
 }finally{await page.close();fs.rmSync(dir,{recursive:true,force:true});}
};
