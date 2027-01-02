/* Template, problem file, review and save of synthetic people. */
const assert=require('node:assert/strict'),{execFileSync}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
module.exports=async({context,base})=>{
 const page=await context.newPage(),dir=fs.mkdtempSync(path.join(os.tmpdir(),'people-')),errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 const fill=(name,rows)=>{const target=path.join(dir,name);execFileSync(process.env.PYTHON||'python',['-c',
  'import sys,json\nfrom openpyxl import load_workbook\nb=load_workbook(sys.argv[1]);s=b["Люди"];r=b["Звання"]["A2"].value\nfor x in json.loads(sys.argv[3]):\n    s.append([r if v=="@" else v for v in x])\nb.save(sys.argv[2])',
  path.join(dir,'people.xlsx'),target,JSON.stringify(rows)]);return target;};
 const upload=async file=>{await page.setInputFiles('#file',file);await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Перевірити'}).click()]);};
 try{
  await page.goto(base+'/persons');await page.getByRole('link',{name:'Імпорт з Excel'}).click();await page.waitForURL('**/admin/people-import');
  const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('link',{name:'Завантажити шаблон'}).click()]);
  await download.saveAs(path.join(dir,'people.xlsx'));
  await upload(fill('bad.xlsx',[['Браузеренко','Тест',null,'ч','31.02.1990',null,null,'@']]));
  assert.match(await page.locator('.alert-danger').innerText(),/Рядок 2: Дата народження/);assert.equal(await page.getByRole('button',{name:'Додати людей'}).count(),0);
  await page.getByRole('link',{name:'Завантажити виправлений файл'}).click();
  await upload(fill('good.xlsx',[['Браузеренко','Тест',null,'ч','01.02.1990',null,'А-1','@','5','2024'],['Браузеренко','Тест',null,'ч',null,null,null,'@']]));
  assert.equal(await page.locator('[data-count=new]').innerText(),'1');assert.equal(await page.locator('[data-count=possible]').innerText(),'1');
  for(const width of [390,1440]){await page.setViewportSize({width,height:900});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   if(process.env.IMPORT_SHOTS)await page.screenshot({path:`${process.env.IMPORT_SHOTS}/import-${width}.png`,fullPage:true});}
  await Promise.all([page.waitForNavigation(),page.getByRole('button',{name:'Додати людей'}).click()]);
  assert.match(await page.locator('.alert-success').innerText(),/Додано людей: 1. Пропущено: 1/);
  if(process.env.IMPORT_SHOTS)await page.screenshot({path:`${process.env.IMPORT_SHOTS}/import-done.png`,fullPage:true});
  await page.goto(base+'/persons');assert.equal(await page.getByText('Браузеренко').count()>0,true);assert.deepEqual(errors,[]);
  console.log('PASS people import: template, row errors, review, possible duplicate skipped, saved');
 }finally{await page.close();fs.rmSync(dir,{recursive:true,force:true});}
};
