const assert = require("node:assert/strict");

module.exports = async ({context, base}) => {
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("dialog", dialog => dialog.accept());
    const click = name => page.getByRole("button", {name, exact: true}).click();
    const save = async () => {
        await Promise.all([page.waitForNavigation(), click("Зберегти")]);
    };
    async function performer(surname) {
        await page.fill("#member-filter", surname);
        const options = page.locator("#performer optgroup option:not([hidden])");
        assert.equal(await options.count(), 1);
        await page.selectOption("#performer", await options.first().getAttribute("value"));
    }
    async function checkThemes(name) {
        for (const theme of ["light", "military", "dark"]) {
            await page.locator(".ui-user-toggle").click();
            await page.selectOption("#ui-theme", theme);
            await page.locator(".ui-user-toggle").click();
            assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
            for (const width of [390, 1440]) {
                await page.setViewportSize({width, height: 960});
                assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
                if (process.env.REPORT_SCREENSHOTS) {
                    await page.screenshot({path: `${process.env.REPORT_SCREENSHOTS}/${name}-${theme}-${width}.png`, fullPage:true});
                }
            }
        }
    }

    try {
        await page.goto(base + "/admin");
        await page.locator('[data-bs-target="#app-sidebar"]').click();
        await page.locator('a[href="/admin/reports"]').click();
        await page.getByRole("link", {name:"Довідник посадових осіб"}).click();
        await page.fill("#position-nominative","командир частини");
        await page.fill("#position-dative","командиру частини");
        await page.fill("#position-genitive","командира частини");
        await page.selectOption("#rank",{index:1});
        await page.selectOption("#sex","male");
        await page.fill("#surname","Зразковий");
        await page.fill("#name","Іван");
        await page.locator("#official details summary").click();
        await page.fill("[name=manual_surname_dative]","Зразковому");
        await page.fill("[name=manual_name_dative]","Іванові");
        await page.waitForFunction(() => document.querySelector("#official-preview").textContent.includes("Іванові ЗРАЗКОВОМУ"));
        assert.match(await page.innerText("#official-preview"), /^Командиру частини/);
        await save();
        assert.ok(!decodeURIComponent(page.url()).includes("Зразковий"));
        await page.waitForFunction(() => document.querySelector("#official-preview").textContent.includes("Іванові ЗРАЗКОВОМУ"));
        await page.fill("#office-filter","інша");
        assert.equal(await page.locator("[data-official]:visible").count(),0);
        await page.fill("#office-filter","ЗРАЗКОВИЙ");
        assert.equal(await page.locator("[data-official]:visible").count(),1);
        await checkThemes("officials");
        await page.getByRole("link", {name:/До макетів/}).click();
        await click("+ Новий макет");
        await page.fill("#layout-name","Синтетичний макет");
        await page.selectOption("#layout-office",{label:"командир частини"});
        await save();
        await page.locator("[data-layout]").waitFor();
        assert.match(await page.innerText("[data-layout]"),/ЗРАЗКОВИЙ/);
        await click("+ Вказати Т.в.о.");
        await page.selectOption("#acting-office",{label:"командир частини"});
        await performer("альфа");
        await save();
        await page.locator("[data-appointment]").waitFor();
        assert.match(await page.innerText("[data-layout]"),/Т.в.о. командира частини.*АЛЬФА/);
        await click("Замінити");
        await performer("бета");
        await save();
        assert.match(await page.innerText("[data-layout]"),/БЕТА/);
        await checkThemes("reports");
        await Promise.all([page.waitForNavigation(),click("Повернути штатного")]);
        assert.match(await page.innerText("[data-layout]"),/ЗРАЗКОВИЙ/);
        await click("Копіювати");
        await save();
        assert.equal(await page.locator("[data-layout]").count(),2);
        await Promise.all([page.waitForNavigation(),page.locator("[data-disable]").last().click()]);
        assert.equal(await page.locator("[data-layout]").count(),1);
        await click("Перейменувати");
        await page.fill("#layout-name", "Оновлений макет");
        await save();
        assert.equal(await page.innerText("[data-layout] th"), "Оновлений макет");
        await require("./report_screen.cjs")({page, context, base});
        assert.deepEqual(errors,[]);
        console.log("PASS reports: directory, preview, layouts, acting, three themes, mobile and desktop");
    } finally {
        await page.close();
    }
};
