const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const {execFileSync} = require("node:child_process");

module.exports = async ({context, base}) => {
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const field = id => page.locator("#" + id);
    const checkPreview = text => page.waitForFunction(
        expected => document.querySelector("#preview").textContent === expected, text);
    async function download(id) {
        const ready = page.waitForEvent("download");
        await field(id).click();
        return fs.readFile(await (await ready).path());
    }
    try {
        await page.goto(base + "/admin");
        await page.getByRole("link", {name:"Конструктор полів DOCX"}).click();
        if (process.env.DOCX_SHOTS) await page.screenshot({path:"/tmp/dg-start.png", fullPage:true});
        await field("sample").click();
        await checkPreview("командирові першої роти");
        assert.equal(await page.locator("#slots button").count(), 7);
        if (process.env.DOCX_SHOTS) await page.screenshot({path:"/tmp/dg-open.png", fullPage:true});
        await field("format").selectOption("short");
        await checkPreview("ком. роти");
        assert.equal(await field("case").isVisible(), false);
        assert.equal(await field("test").isDisabled(), true);
        await field("cancel").click();
        await checkPreview("командирові першої роти");
        await field("case").selectOption("genitive");
        await field("role").selectOption("");
        await field("custom").fill("Свідок 1");
        await checkPreview("командира першої роти");
        await field("apply").click();
        await field("search").fill("свідок");
        assert.equal(await page.locator("#slots button").count(), 1);
        await field("search").fill("");
        const template = await download("template");
        await field("upload").setInputFiles({name:"saved.docx", mimeType:"application/octet-stream",buffer:template});
        await page.getByText("saved.docx").waitFor();
        await checkPreview("командира першої роти");
        assert.equal(await field("role").inputValue(),"Свідок 1");
        await field("mode").selectOption("manual");
        await page.getByText(/Заповніть поле/).waitFor();
        await field("test").click();
        await field("message").filter({hasText:"Поле №1"}).waitFor();
        await field("mode").selectOption("demo");
        await checkPreview("командира першої роти");
        await page.locator("#sources input").fill("Власне <поле>");
        await checkPreview("Власне <поле>");
        await field("apply").click();
        const output = await download("test");
        const read = data => execFileSync(process.env.PYTHON || "python3",
            ["-c", "import io,sys,zipfile;sys.stdout.buffer.write(zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())).read('word/document.xml'))"],
            {input:data}).toString();
        assert.ok(read(output).includes("Власне &lt;поле&gt;"));
        assert.ok(!read(await download("template")).includes("Власне"));
        await page.setViewportSize({width:390,height:844});
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
        const untagged = execFileSync(process.env.PYTHON || "python3", ["-c",
            "import sys;from tests.test_document_generator import template;sys.stdout.buffer.write(template(None,None))"]);
        await field("upload").setInputFiles({name:"blank.docx",mimeType:"application/octet-stream",buffer:untagged});
        await page.getByText("blank.docx").waitFor();
        assert.equal(await field("template").isDisabled(),true);
        await field("field").selectOption("name");
        await field("format").selectOption("initial");
        await checkPreview("І.");
        assert.equal(await field("case").isVisible(),false);
        await field("apply").click();
        await page.getByText("Призначено 1 з 2").waitFor();
        const blank = read(await download("test"));
        assert.ok(blank.includes("І.") && blank.includes("старий"));
        assert.deepEqual(errors, []);
        console.log("PASS DOCX designer: choices, validation, manual input, downloads, reopen and mobile layout");
    } finally {
        await page.close();
    }
};
