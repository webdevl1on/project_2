const {openAssignment,openStaffActions}=require('./table_helpers.cjs');
/* Run from the repository root:
 * PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs
 * Requires Playwright for Node; Bootstrap is fetched from the same CDN as the page.
 */
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const net = require("node:net");
const path = require("node:path");
const { chromium } = require("playwright");
const { randomBytes } = require("node:crypto");
const fs = require('node:fs');
const os = require('node:os');

async function main() {
    const root = path.resolve(__dirname, "../..");
    const port = await new Promise(resolve => {
        const socket = net.createServer();
        socket.listen(0, "127.0.0.1", () => {
            const port = socket.address().port;
            socket.close(() => resolve(port));
        });
    });
    const base = `http://localhost:${port}`;
    const assets = {};
    for (const version of ["5.3.3", "5.3.8"]) {
        for (const file of ["js/bootstrap.bundle.min.js", "css/bootstrap.min.css"]) {
            assets[`${version}/${file}`] = execFileSync("curl", ["--fail", "--silent", "--show-error", "--location",
                `https://cdn.jsdelivr.net/npm/bootstrap@${version}/dist/${file}`]);
        }
    }
    const adminToken = randomBytes(32).toString("base64url");
    const privateStorage = fs.mkdtempSync(path.join(os.tmpdir(),'project2-document-browser-'));
    Object.assign(process.env,{PROJECT2_ENV:'testing',DATABASE_URL:'sqlite:///'+path.join(privateStorage,'app.sqlite3')});
    const devEnv={PROJECT2_AUTH_ENABLED:['open_access','profile_dates','document_ui','document_workflow','additional_records','profile_details'].includes(process.env.COLUMN_STAGE)?'0':'1'};
    if(process.env.COLUMN_STAGE==='dev_auth'){
        const devDatabase=path.join(privateStorage,'dev_auth_test.sqlite3');fs.writeFileSync(devDatabase,'');
        Object.assign(devEnv,{PROJECT2_DEV_AUTH_BYPASS:'1',PROJECT2_DEV_AUTH_DATABASE:devDatabase});
    }
    const server = spawn(process.env.PYTHON || "python3",
        ["-m", "tests.browser.serve_column_visibility", String(port)], {
            cwd: root, env: { ...process.env, ...devEnv, PROJECT2_ENV:"testing", DATABASE_URL:"sqlite:///"+path.join(privateStorage,"app.sqlite3"), PROJECT2_BROWSER_DATABASE: path.join(privateStorage,"browser.sqlite3"), PROJECT2_ADMIN_TOKEN: adminToken, PROJECT2_ADMIN_ALLOW_HTTP: "1", PROJECT2_AUTH_ALLOW_LOCAL_HTTP: '1', PROJECT2_MFA_KEYS:JSON.stringify({test:'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='}),PROJECT2_MFA_CURRENT_KEY:'test',PROJECT2_WEBAUTHN_RP_ID:'localhost',PROJECT2_WEBAUTHN_ORIGINS:JSON.stringify([base]),PROJECT2_DOCUMENT_STORAGE: privateStorage },
        });
    let serverOutput = "";
    server.stderr.on("data", data => { serverOutput += data; });
    let browser;
    try {
        let ready = false;
        for (let attempt = 0; attempt < 100; attempt += 1) {
            if (server.exitCode !== null) throw new Error(serverOutput);
            try {
                if ((await fetch(`${base}/auth/login`)).ok) { ready = true; break; }
            } catch { /* Server is still starting. */ }
            await new Promise(resolve => setTimeout(resolve, 100));
        }
        assert.ok(ready, serverOutput || "Test server did not start");
        browser = await chromium.launch({
            ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
            headless: true,
            args: ["--no-sandbox"],
        });
        const context = await browser.newContext({locale:'en-US'});
        context.setDefaultTimeout(10000);
        context.setDefaultNavigationTimeout(20000);
        await context.route("https://cdn.jsdelivr.net/npm/bootstrap@*/dist/**", route => {
            const file = route.request().url().split("/dist/")[1];
            const version = route.request().url().split("bootstrap@")[1].split("/")[0];
            return route.fulfill({ body: assets[`${version}/${file}`], contentType: file.endsWith(".js") ? "application/javascript" : "text/css" });
        });
        const {complete}=require('./mfa_helpers.cjs');
        context.on('page',tab=>tab.on('framenavigated',async frame=>{if(frame===tab.mainFrame()&&new URL(frame.url()).pathname==='/auth/mfa'){try{const done=await complete(context.request,base);await tab.goto(base+(await done.json()).redirect_to);}catch(error){console.error(error);}}}));
        async function signIn(){
            const response=await context.request.post(base+'/auth/login',{data:{username:'browser-admin',password:adminToken}});
            assert.equal(response.status(),200,await response.text());
        }
        const rawPost=context.request.post.bind(context.request);
        context.request.post=async(url,options={})=>{
            const target=new URL(url,base);
            if(target.origin===base&&target.pathname!=='/auth/login'){
                const me=await context.request.get(base+'/auth/me');
                if(me.ok())options={...options,headers:{'X-CSRF-Token':(await me.json()).csrf_token,...options.headers}};
            }
            const response=await rawPost(url,options);
            if(target.origin===base&&target.pathname==='/auth/login'&&response.ok())return complete(context.request,base,rawPost);
            return response;
        };
        await signIn();
        const suites = ["ui_design", "ui_api", "presets", "layout", "filters", "history", "integration", "dates", "domain_dates", "catalog", "copy", "staff", "organization", "organization_staff", "events", "journal", "event_lifecycle", "event_corrections", "journal_snapshot", "history_forms", "assignment_history", "security", "account_management", "security_mfa", "access_control", "name_cases", "geography", "contacts", "personnel", "service_bases", "documents", "workspace", "medical", "injury_vlk", "vlk_workflow"];
        if (process.env.COLUMN_STAGE) {
            assert.ok([...suites,'document_designer','reports','date_format','people_import','access_forms','staff_review','dev_auth','open_access','profile_dates','document_ui','document_workflow','additional_records','profile_details'].includes(process.env.COLUMN_STAGE));
            await require(`./${process.env.COLUMN_STAGE}.cjs`)({ context, base, adminToken, assets });
            return;
        }
        const page = await context.newPage();
        const errors = [];
        context.on("page", tab => tab.on("pageerror", error => errors.push(error.message)));
        page.on("pageerror", error => errors.push(error.message));
        const picker = page.locator("[data-column-picker]");
        const table = page.locator("#person-positions");
        const toggle = picker.locator("[data-column-toggle]");
        const choice = key => picker.locator(`[data-visibility-tree] [data-column-choice="${key}"]`);
        const group = key => picker.locator(`[data-visibility-tree] [data-column-group]:has([aria-controls$="-group-${key}"])`);
        const visibleHeaders = () => table.locator("thead th:visible").count();
        const visit = (query = "") => page.goto(`${base}/person-positions${query}`);
        const apply = () => picker.locator("[data-column-apply]").click();
        async function scenario(name, check) { await check(); console.log(`PASS: ${name}`); }

        await scenario("defaults without saved settings", async () => {
            await visit();
            assert.equal(await visibleHeaders(), 13);
            assert.equal(await table.locator("tbody tr").count(), 3);
            assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("project2:table-history:person-positions")).entries.length), 1);
        });

        await scenario("whole group, partial indeterminate, collapse and apply", async () => {
            await toggle.click();
            const positionGroup = group("position");
            const checkbox = positionGroup.locator("[data-column-group-choice]");
            await checkbox.check();
            await checkbox.uncheck();
            assert.equal(await positionGroup.locator("[data-column-choice]:checked").count(), 0);
            await checkbox.check();
            assert.equal(await positionGroup.locator("[data-column-choice]:checked").count(), 14);
            await checkbox.uncheck();
            assert.equal(await visibleHeaders(), 13); // Draft does not change the table yet.
            await choice("position_number").check();
            assert.equal(await checkbox.evaluate(element => element.indeterminate), true);
            await positionGroup.locator("[data-column-expand]").click();
            assert.equal(await choice("position_number").isVisible(), false);
            await positionGroup.locator("[data-column-expand]").click();
            assert.equal(await choice("position_number").isChecked(), true);
            await apply();
            assert.equal(await visibleHeaders(), 10);
            assert.equal(await table.locator('td[data-column-key="unit_short"]:visible').count(), 0);
            assert.equal(await table.locator("tbody tr").count(), 3);
        });

        await scenario("reload persistence and closing without applying", async () => {
            await page.reload();
            assert.equal(await visibleHeaders(), 10);
            await toggle.click();
            await choice("surname").uncheck();
            await page.keyboard.press("Escape");
            assert.equal(await table.locator('th[data-column-key="surname"]').isVisible(), true);
            await toggle.click();
            assert.equal(await choice("surname").isChecked(), true);
            await picker.locator("[data-column-reset]").click();
            assert.equal(await picker.locator("[data-visibility-tree] [data-column-choice]:checked").count(), 13);
            assert.equal(await visibleHeaders(), 10);
            await apply();
            assert.equal(await visibleHeaders(), 13);
        });

        await scenario("cannot hide every informational column; show all", async () => {
            await toggle.click();
            await group("position").locator("[data-column-group-choice]").check();
            await group("position").locator("[data-column-group-choice]").uncheck();
            await group("person").locator("[data-column-group-choice]").check();
            await group("person").locator("[data-column-group-choice]").uncheck();
            await group("rank").locator("[data-column-group-choice]").check();
            await group("rank").locator("[data-column-group-choice]").uncheck();
            await choice("event_on_date").uncheck();
            assert.equal(await picker.locator("[data-column-apply]").isDisabled(), true);
            assert.equal(await picker.locator("[data-column-error]").isVisible(), true);
            assert.equal(await choice("row_number").isChecked(), true);
            assert.equal(await choice("assignment").isChecked(), true);
            await picker.locator("[data-column-all]").click();
            assert.equal(await picker.locator("[data-column-apply]").isEnabled(), true);
            await apply();
        });

        await scenario("malformed storage, obsolete keys and invalid selections", async () => {
            const values = ["broken json", "null", "[]", JSON.stringify({ version: 99 }),
                JSON.stringify({ version: 1, visibility: { removed: false, surname: "wrong" } }),
                JSON.stringify({ version: 1, visibility: Object.fromEntries(
                    ["position_number", "unit_short", "name_short", "name_nominative", "rank", "full_name", "surname", "name", "patronymic", "birth_date", "event_on_date"].map(key => [key, false])) })];
            for (const value of values) {
                await page.evaluate(value => localStorage.setItem("project2:table-columns:person-positions", value), value);
                await page.reload();
                assert.equal(await visibleHeaders(), 13);
            }
        });

        await scenario("unrelated hidden columns preserve visible cascade filters, sorting and assignment forms", async () => {
            await toggle.click();
            await choice("surname").uncheck();
            await choice("name_short").uncheck();
            await apply();
            await table.locator('th[data-column-key="unit_short"] [data-bs-toggle="dropdown"]').click();
            const menu = page.locator('[data-filter-key="unit_short"]');
            await menu.locator('input[value="Перший"]').check();
            await Promise.all([page.waitForURL(url => url.searchParams.has("unit_short")), menu.locator(".apply-filter").click()]);
            assert.equal(await table.locator("tbody tr").count(), 2);
            assert.equal(await table.locator('th[data-column-key="surname"]').isVisible(), false);
            await Promise.all([page.waitForURL(url => url.searchParams.get("direction") === "desc"),
                table.locator('th[data-column-key="position_number"] .position-column-heading > a').click()]);
            assert.deepEqual((await table.locator('td[data-column-key="position_number"]').allTextContents()).map(value => value.trim()), ["20", "10"]);
            const url = page.url();
            assert.equal(new URL(url).searchParams.get("filter_order"), "unit_short");
            await toggle.click();
            await choice("rank").uncheck();
            await apply();
            assert.equal(page.url(), url);
            await openAssignment(table.locator("tbody tr").first());
            const form = table.locator("tbody tr").first().locator(".person-assignment-form");
            await form.locator('[data-person-label]').click();
            await form.locator('[data-person-option=""]').click();
            await form.locator('[type=submit]').click();
            await page.locator('#staff-assignment-confirm').waitFor({state:'visible'});
            await Promise.all([page.waitForNavigation(),page.locator('[data-assignment-confirm-yes]').click()]);
            assert.equal(await table.locator("tbody tr").first().locator('[data-person-value]').inputValue(), "");
            await openAssignment(table.locator("tbody tr").first());
            const restored=table.locator("tbody tr").first().locator(".person-assignment-form");
            await restored.locator('[data-person-label]').click();
            await restored.locator('[data-person-option="2"]').click();
            await Promise.all([page.waitForNavigation(),restored.locator('[type=submit]').click()]);
            assert.equal(await table.locator("tbody tr").first().locator('[data-person-value]').inputValue(), "2");
            assert.equal(new URL(page.url()).searchParams.get('filter_order'),'unit_short');
            assert.equal(new URL(page.url()).searchParams.get('direction'),'desc');
            assert.equal(await visibleHeaders(), 10);
        });

        await scenario("empty-table colspan follows visibility", async () => {
            await visit("?position_number=999999");
            assert.equal(await table.locator("[data-column-empty]").getAttribute("colspan"), String(await visibleHeaders()));
        });

        await scenario("reusable component, independent storage and configured hidden default", async () => {
            await page.goto(`${base}/_column-test/two-tables`);
            const first = picker.nth(0);
            const second = picker.nth(1);
            assert.equal(await page.locator('#example-first th[data-column-key="code"]').isVisible(), false);
            await first.locator("[data-column-toggle]").click();
            await first.locator('[data-visibility-tree] [data-column-choice="code"]').check();
            await first.locator('[data-visibility-tree] [data-column-choice="title"]').uncheck();
            await first.locator("[data-column-apply]").click();
            assert.equal(await page.locator('#example-first th[data-column-key="code"]').isVisible(), true);
            assert.equal(await page.locator('#example-second th[data-column-key="code"]').isVisible(), false);
            await page.reload();
            assert.equal(await page.locator('#example-first th[data-column-key="title"]').isVisible(), false);
            await first.locator("[data-column-toggle]").click();
            await first.locator("[data-column-reset]").click();
            assert.equal(await first.locator('[data-visibility-tree] [data-column-choice="title"]').isChecked(), true);
            assert.equal(await first.locator('[data-visibility-tree] [data-column-choice="code"]').isChecked(), false);
            await first.locator("[data-column-apply]").click();
            assert.equal(await page.locator('#example-first th[data-column-key="code"]').isVisible(), false);
            await second.locator("[data-column-toggle]").click();
            await second.locator('[data-visibility-tree] [data-column-choice="title"]').uncheck();
            assert.equal(await second.locator("[data-column-apply]").isDisabled(), true);
        });

        await scenario("storage denial does not break column controls", async () => {
            const blocked = await context.newPage();
            await blocked.addInitScript(() => {
                Object.defineProperty(window, "localStorage", { get() { throw new Error("Storage denied"); } });
            });
            await blocked.goto(`${base}/person-positions`);
            await blocked.locator("[data-column-toggle]").click();
            await blocked.locator('[data-visibility-tree] [data-column-choice="surname"]').uncheck();
            await blocked.locator("[data-column-apply]").click();
            assert.equal(await blocked.locator('th[data-column-key="surname"]').isVisible(), false);
            assert.equal(await blocked.locator("[data-column-storage-error]").isVisible(), true);
            await blocked.close();
        });

        await scenario("mobile dropdown fits viewport and no JavaScript errors", async () => {
            await visit();
            await page.setViewportSize({ width: 390, height: 844 });
            await toggle.click();
            const box = await picker.locator(".column-visibility-menu").boundingBox();
            assert.ok(box.x >= 0 && box.x + box.width <= 390);
            assert.deepEqual(errors, []);
        });
        for (const suite of suites) { await context.clearCookies(); await signIn(); await context.request.post(base+"/_column-test/reset"); await signIn(); await require(`./${suite}.cjs`)({ context, base, adminToken, assets }); }
    } catch (error) {
        if(serverOutput.includes("Traceback"))console.error(serverOutput);
        throw error;
    } finally {
        if (browser) await browser.close();
        server.kill();
        fs.rmSync(privateStorage,{recursive:true,force:true});
    }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
