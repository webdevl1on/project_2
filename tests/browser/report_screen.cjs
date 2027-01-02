const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");

// Continue from the synthetic layout and directory set up in reports.cjs.
module.exports = async ({page, context, base}) => {
    const failures = [];
    page.on("console", entry => { if (entry.type() === "error") failures.push(entry.text()); });
    const url = base + "/admin/reports";
    const id = await page.locator("[data-layout]").getAttribute("data-layout");
    const get = async () => (await context.request.get(url+"/layouts/"+id)).json();
    const saved = await get();
    const layout = saved.layout;
    const [address,,body] = layout.reports[0].blocks;
    const field = (field,format,register) => ({type:"field",field,format,case:"nominative",register});
    const text = text => ({type:"text",text});
    body.paragraphs = [
        [text("Я, "), field("position","full","lower"), text(", "), field("rank","full","lower"),
            text(" "),field("full_name","sign","keep"),text(", прошу надати мені частину щорічної основної відпустки тривалістю 14 календарних днів.")],
        [text("Під час відпустки перебуватиму за місцем проживання. Про повернення доповім у встановленому порядку.")]
    ];
    address.candidates = [Number((await page.locator("#layout-office optgroup").first().locator("option").nth(1).getAttribute("value")).split(":")[1])];
    const updated = await context.request.post(url+"/layouts/"+id+"/update",{data:{revision:saved.revision,layout,name:"Щорічна відпустка"}});
    assert.equal(updated.status(),200);
    const click = name => page.getByRole("button",{name,exact:true}).click();
    const card = type => page.locator('[data-kind="'+type+'"]').first();
    const wait = () => page.locator("#rs-paper:not([aria-busy]) .ReportTitle").first().waitFor();
    const shot = async name => {
        if (process.env.REPORT_SCREENSHOTS) {
            await page.screenshot({path:process.env.REPORT_SCREENSHOTS+"/"+name+".png"});
        }
    };
    const choose = async (scope,name) => {
        await scope.locator('input[type=search]').fill(name);
        await scope.locator(".rs-person").filter({hasText:name}).first().click();
        await wait();
    };
    async function themes(name) {
        for (const theme of ["dark","military","light"]) {
            await page.locator(".ui-user-toggle").click();
            await page.selectOption("#ui-theme",theme);
            await page.locator(".ui-user-toggle").click();
            assert.equal(await page.locator("html").getAttribute("data-theme"),theme);
            for (const width of [390,1440]) {
                await page.setViewportSize({width,height:920});
                assert.ok(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight+1 && document.documentElement.scrollWidth <= innerWidth+1));
                if (width === 390) {
                    assert.equal(await page.isVisible("#rs-divider"),false);
                    await shot(name+"-"+theme+"-mobile");
                    await click("Перегляд");
                    await page.locator("#rs-paper").waitFor();
                    await shot(name+"-"+theme+"-paper");
                    await click("Редагування");
                } else {
                    assert.ok(await page.isVisible("#rs-divider"));
                    await shot(name+"-"+theme);
                }
            }
        }
    }
    await page.setViewportSize({width:1440,height:920});
    await page.getByRole("link",{name:"Редагувати макет"}).click();
    await wait();
    assert.equal(await page.locator("#save-word,[data-mode]").count(),0);
    assert.ok(await page.isVisible(".rs-layout"));
    assert.match(await page.innerText("#rs-paper"), /ПЕТРЕНКО/);
    await card("address").locator(".rs-toggle").click();
    assert.equal(await page.getByLabel("Т.в.о.",{exact:true}).count(),0);
    await page.locator('[data-bs-target="#app-sidebar"]').click();
    await page.locator("#app-sidebar.show").waitFor();
    await page.keyboard.press("Escape");
    await page.locator("#app-sidebar").waitFor({state:"hidden"});
    await themes("layout");
    const recommended = card("address").locator(".rs-candidates");
    await card("address").getByText("Рекомендовані посади для Т.в.о.").click();
    await recommended.locator("input:checked").waitFor();
    assert.equal(await recommended.locator("input:checked").count(),1);
    await card("address").locator(".rs-toggle").click();
    const titles = page.locator("#rs-paper .ReportTitle");
    const titleInput = card("title").getByLabel("Текст заголовка");
    assert.deepEqual(await page.locator("[data-kind]").evaluateAll(items => items.map(b=>b.dataset.kind)),
        ["address","title","body","signature","approval"]);
    await titles.first().click();
    assert.ok(await titleInput.evaluate(node => node === document.activeElement));
    assert.equal(await titleInput.inputValue(),"РАПОРТ");
    assert.equal(await card("title").getByRole("button",{name:"Прибрати блок"}).count(),0);
    await titleInput.fill("ЗАЯВА");
    await wait();
    assert.equal(await titles.first().innerText(),"ЗАЯВА");
    await click("Повернути «РАПОРТ»");
    assert.equal(await titleInput.inputValue(),"РАПОРТ");
    await titleInput.fill("Клопотання");
    await card("title").locator(".rs-toggle").click();
    await wait();
    await card("approval").locator(".rs-grip").dragTo(card("signature").locator(".rs-toggle"));
    assert.deepEqual(await page.locator("[data-kind]").evaluateAll(items => items.map(b=>b.dataset.kind)),
        ["address","title","body","approval","signature"]);
    await card("approval").getByRole("button",{name:"Прибрати блок"}).click();
    await click("Скасувати вилучення");
    await wait();
    assert.equal(await page.locator("#rs-paper .rs-placeholder").count(),1);
    await card("approval").getByRole("button",{name:"Прибрати блок"}).click();
    await click("+ Додати рапорт");
    await wait();
    const last = page.locator('[data-kind="address"]').last();
    await last.getByText("Командування частини",{exact:true}).click();
    await wait();
    await page.locator('[data-kind="signature"]').last().locator(".rs-toggle").click();
    assert.equal(await page.getByLabel("Хто підписує").inputValue(),address.id);
    await page.getByLabel("Хто підписує").selectOption("person");
    await wait();
    await page.getByLabel("Хто підписує").selectOption(address.id);
    await wait();
    await page.locator('[data-kind="signature"]').last().locator(".rs-toggle").click();
    await click("Зберегти макет");
    await page.getByText("Макет збережено.",{exact:true}).waitFor();
    const changed = await get();
    assert.equal(changed.layout.reports[0].blocks[1].text,"Клопотання");
    assert.deepEqual(changed.layout.reports[0].blocks[2],body);
    // A second synthetic office and existing body, supplied through the v1 contract.
    const office = await context.request.post(url+"/officials",{data:{
        name_nominative:"командир бригади",name_genitive:"командира бригади",name_dative:"командиру бригади",
        name:"Петро",surname:"Прикладовий",sex:"male",rank_id:1,
        manual_name_dative:"Петрові",manual_surname_dative:"Прикладовому"
    }});
    assert.equal(office.status(),200);
    const [nextAddress,,nextBody] = changed.layout.reports[1].blocks;
    nextAddress.office.id = (await office.json()).id;
    nextBody.paragraphs = [[text("Клопочу по суті рапорту військовослужбовця про надання відпустки.")]];
    const standard = await (await context.request.post(url+"/layouts/"+id+"/update",{
        data:{revision:changed.revision,layout:changed.layout}
    })).json();
    assert.equal(standard.revision,changed.revision+1);
    await page.getByRole("link",{name:"← Макети"}).click();
    await page.getByRole("link",{name:"Створити рапорт"}).click();
    await wait();
    assert.equal(await page.locator("#save-layout").count(),0);
    assert.equal(await page.locator(".rs-panel").count(),0);
    assert.deepEqual(await titles.allTextContents(),["Клопотання","РАПОРТ"]);
    await titles.first().click();
    await titleInput.fill("ЗАЯВА <А & Б>");
    await wait();
    assert.deepEqual(await titles.allTextContents(),["ЗАЯВА <А & Б>","РАПОРТ"]);
    await card("title").locator(".rs-toggle").click();
    await click("Зберегти Word");
    const missingBody = page.locator("#rs-errors button").filter({hasText:"Тіло рапорту"});
    await missingBody.first().click();
    assert.equal(await page.locator(".rs-body mark:focus").innerText(),"Посада");
    await missingBody.nth(1).click();
    assert.equal(await page.locator(".rs-body mark:focus").innerText(),"Військове звання");
    await page.locator(".rs-open .rs-toggle").click();
    await page.locator("#rs-blocks > .rs-card .rs-toggle").click();
    await choose(page.locator("#rs-blocks > .rs-card"),"Альфа");
    await page.locator("#rs-blocks > .rs-card .rs-toggle").click();
    await page.locator("#rs-paper .ReportBody").first().click();
    assert.ok(await page.isVisible(".rs-body"));
    await page.locator("#rs-editor").evaluate(e=>e.scrollTop=0);
    await themes("create");
    const divider = page.locator("#rs-divider");
    const rect = await divider.boundingBox();
    const y = rect.y + rect.height/2;
    const initial = await page.locator("#rs-paper").boundingBox();
    await page.mouse.move(rect.x+5,y);
    await page.mouse.down();
    await page.mouse.move(500,y,{steps:12});
    await page.mouse.up();
    assert.ok(Number(await divider.getAttribute("aria-valuenow")) < 40);
    await page.waitForFunction(width => document.querySelector("#rs-paper").getBoundingClientRect().width > width+50,initial.width);
    await divider.press("End");
    assert.equal(await divider.getAttribute("aria-valuenow"),"70");
    await divider.press("ArrowLeft");
    assert.equal(await divider.getAttribute("aria-valuenow"),"68");
    await divider.dblclick();
    assert.equal(await divider.getAttribute("aria-valuenow"),"50");
    const touch = await context.newCDPSession(page);
    try {
        await touch.send("Emulation.setTouchEmulationEnabled",{enabled:true});
        await touch.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x:rect.x+5,y}]});
        await touch.send("Input.dispatchTouchEvent",{type:"touchMove",touchPoints:[{x:240,y}]});
        await touch.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});
        assert.equal(await divider.getAttribute("aria-valuenow"),"30");
    } finally {
        await touch.send("Emulation.setTouchEmulationEnabled",{enabled:false});
        await touch.detach();
    }
    await divider.dblclick();
    assert.equal(await divider.getAttribute("aria-valuenow"),"50");
    await click("Збільшити");
    await click("Збільшити");
    const scroll = selector => page.locator(selector).evaluate(el=>{el.scrollTop=95;return el.scrollTop;});
    assert.ok(await scroll("#rs-editor")>0);
    const top = await page.locator("#rs-editor").evaluate(el=>el.scrollTop);
    assert.ok(await scroll("#rs-scroll")>0);
    assert.equal(await page.locator("#rs-editor").evaluate(el=>el.scrollTop),top);
    assert.equal(await page.evaluate(()=>window.scrollY),0);
    await click("За шириною");

    await card("address").locator(".rs-toggle").click();
    await card("address").getByLabel("Т.в.о.",{exact:true}).check();
    await wait();
    await card("address").locator(".rs-person").filter({hasText:"Бета"}).click();
    await wait();
    assert.match(await card("address").innerText(),/Т.в.о. вказано лише в цьому рапорті/);
    const resolve = async () => (await context.request.post(url+"/resolve",{data:{office:address.office}})).json();
    assert.equal((await resolve()).acting,false);
    assert.match(await page.innerText("#rs-paper"),/Т\.в\.о\. командира частини/);
    await click("Запам’ятати для всіх рапортів");
    await page.getByText("Загальний вибір адресата оновлено.",{exact:true}).waitFor();
    await wait();
    assert.equal((await resolve()).acting,true);
    await click("Стандартні, за штатом");
    await wait();
    assert.doesNotMatch(await page.innerText("#rs-paper"),/Т\.в\.о\./);
    // Hold the first current-mode preview until a newer standard-mode preview is visible.
    const previewURL = url + "/preview";
    let hold;
    const held = new Promise(resolve => {hold=resolve;});
    await page.route(previewURL,hold,{times:1});
    await Promise.all([page.waitForRequest(previewURL),click("Поточні")]);
    const delayed = await held;
    const earlier = await delayed.fetch();
    await click("Стандартні, за штатом");
    await wait();
    const delivered = page.waitForResponse(response => response.url() === previewURL);
    await delayed.fulfill({response:earlier});
    await (await delivered).finished();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.doesNotMatch(await page.innerText("#rs-paper"),/Т\.в\.о\./);
    await click("Поточні");
    await wait();
    assert.match(await page.innerText("#rs-paper"),/Т\.в\.о\. командира частини/);
    await card("address").getByLabel("Т.в.о.",{exact:true}).uncheck();
    await wait();
    assert.equal((await resolve()).acting,true);
    const restored = page.waitForResponse(r=>r.url().endsWith("/end"));
    await click("Повернути штатного в усіх");
    await restored;
    await wait();
    assert.equal((await resolve()).acting,false);
    await card("address").getByText("Командири підрозділу",{exact:true}).click();
    await card("address").getByLabel("Посада адресата").selectOption({index:2});
    await wait();
    await page.getByText("Вибрати Т.в.о.",{exact:true}).waitFor();
    await card("address").getByText("Командування частини",{exact:true}).click();
    await card("address").getByLabel("Посада адресата").selectOption({label:"командир частини"});
    await wait();
    await card("address").getByLabel("Джерело · ПІБ").selectOption("manual");
    await card("address").getByLabel("Вручну · ПІБ").fill("Тестові ПРИКЛАДУ");
    await wait();
    assert.match(await page.innerText("#rs-paper"), /Тестові ПРИКЛАДУ/);
    assert.equal(await page.locator("#rs-paper .rs-missing").count(),0);
    const [download] = await Promise.all([page.waitForEvent("download"),click("Зберегти Word")]);
    assert.equal(download.suggestedFilename(),"report.docx");
    execFileSync(process.env.PYTHON || "python3",["-c",`
from docx import Document
import sys
doc = Document(sys.argv[1])
text = " ".join(doc.element.itertext())
assert [p.text for p in doc.paragraphs if p.style.name=="ReportTitle"] == ["ЗАЯВА <А & Б>","РАПОРТ"]
assert "Тестові ПРИКЛАДУ" in text and "АЛЬФА" in text and "ЗРАЗКОВИЙ" in text
`,await download.path()]);
    // Replacing an address and then undoing must keep both offices independent.
    const firstReport = page.locator(".rs-report").first();
    await card("address").getByRole("button",{name:"Прибрати блок"}).click();
    await firstReport.getByRole("button",{name:"+ Додати блок"}).click();
    await firstReport.getByRole("button",{name:"Адресат",exact:true}).click();
    await wait();
    await click("Скасувати вилучення");
    await wait();
    assert.equal(await firstReport.locator('[data-kind="address"]').count(),2);
    assert.equal(await page.locator("#rs-paper").getByText("Тестові ПРИКЛАДУ",{exact:true}).count(),1);
    assert.match(await page.innerText("#rs-paper"),/Іван ЗРАЗКОВИЙ/);
    assert.deepEqual(await get(),standard);
    assert.deepEqual(failures,[]);

    // Deliberately provoke a real 409 in a second tab. Only the expected HTTP status may be logged.
    const tab = await context.newPage();
    tab.on("pageerror",error => failures.push(error.message));
    tab.on("console",entry => {
        if (entry.type() === "error" && !/Failed to load resource.*409/.test(entry.text())) failures.push(entry.text());
    });
    await tab.goto(url + "/" + id + "/edit");
    await tab.locator('[data-kind="address"] .rs-toggle').first().click();
    const source = tab.getByLabel("Джерело · ПІБ");
    await source.selectOption("manual");
    const other = await context.request.post(url+"/layouts/"+id+"/rename",{
        data:{revision:standard.revision,name:"Змінено іншим адміністратором"}
    });
    assert.equal(other.status(),200);
    const [conflict] = await Promise.all([
        tab.waitForResponse(response => response.url().endsWith("/update")),tab.click("#save-layout")
    ]);
    assert.equal(conflict.status(),409);
    await tab.getByText(/Ваші зміни залишились/).waitFor();
    assert.equal(await source.inputValue(),"manual");
    const warning = tab.waitForEvent("dialog");
    const leaving = tab.getByRole("link",{name:"Скасувати"}).click();
    const dialog = await warning;
    assert.equal(dialog.type(),"beforeunload");
    await dialog.accept();
    await leaving;
    await tab.close();
    await require("./report_body.cjs")({page,context,url,id,get,wait,shot});
    assert.deepEqual(failures,[]);
    console.log("PASS report screen: modes, acting, vacancy, split, scrolling, Word, three themes, mobile");
};
