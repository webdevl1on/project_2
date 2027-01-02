/* No page shows ISO or month-first dates, or a bare browser date control. */
const assert=require('node:assert/strict');
module.exports=async({context,base})=>{
 const page=await context.newPage();
 const pages=['/persons','/persons/new','/person_full_info/1','/persons/1/edit','/person-positions','/events?start=2026-10-01&end=2026-10-14','/events/problems','/staff/history','/admin','/admin/organization','/admin/users','/admin/access','/admin/audit','/admin/staff','/account/security','/account/sessions'];
 try{
  for(const address of pages){
   const response=await page.goto(base+address);assert.equal(response.status(),200,address);await page.waitForLoadState('networkidle');
   const found=await page.evaluate(()=>{
    document.querySelectorAll('details').forEach(node=>node.open=true);
    const text=document.body.innerText,wrong=[...text.matchAll(/\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\/\d{1,2}\/\d{4}\b/g)].map(m=>text.slice(Math.max(0,m.index-40),m.index+30));
    const bare=[...document.querySelectorAll('input[type=date]:not([data-date-calendar]),input[type=datetime-local]')].filter(n=>n.checkVisibility()).map(n=>n.name||n.outerHTML.slice(0,80));
    return {wrong,bare};
   });
   assert.deepEqual(found,{wrong:[],bare:[]},address);
  }
  console.log('PASS date format: '+pages.length+' pages show only ДД.ММ.РРРР dates and the shared date control');
 }finally{await page.close();}
};
