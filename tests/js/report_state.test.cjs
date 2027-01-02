const test = require("node:test");
const assert = require("node:assert/strict");
const S = require("../../app/static/js/report_state.js");

function setup(editing=false) {
    const config = {
        editing, defaultTitle:"РАПОРТ", revision:4, maxReports:10, maxBlocks:30, staff:[{id:5}], date:"12.02.2027",
        defaults:{address:[],signature:[]}, layout:{version:1,reports:[{id:"first",author:"Автор",blocks:[
            {id:"block-1",type:"address",office:{source:"staff",id:1},role:"Адресат",fields:[]},
            {id:"body",type:"body",single_person:true,role:"Автор",paragraphs:[[{type:"text",text:"Текст  —  текст"}]]},
            {id:"sign",type:"signature",source:{kind:"author"},fields:[]}
        ]}]}
    };
    const state = S.start(config);
    return {state,config,report:state.layout.reports[0]};
}

test("draft is separate, follows current appointments and omits orphan selections", () => {
    const {state,config,report} = setup();
    const address = report.blocks[0];
    state.people.set("Автор",{id:9,label:"Тест"});
    state.overrides.set(address.id,{source:"staff",id:12});
    assert.equal(S.payload(state).mode,"current");
    assert.deepEqual(S.payload(state).people,{"Автор":9});
    S.remove(state,report,address);
    assert.deepEqual(S.payload(state).overrides,{});
    state.undo();
    assert.equal(S.payload(state).overrides[address.id].id,12);
    address.office.id = 25;
    assert.equal(config.layout.reports[0].blocks[0].office.id,1);
});
test("layout editing uses only synthetic data and standard targets", () => {
    const {state} = setup(true);
    state.people.set("Автор",{id:2});
    state.overrides.set("block-1",{source:"staff",id:8});
    const body = S.payload(state);
    assert.equal(body.mode,"standard");
    assert.equal(body.example,true);
    assert.equal(body.people,undefined);
    assert.equal(body.overrides,undefined);
});
test("a replacement address never inherits a removed address's acting person or corrections", () => {
    const {state,config,report} = setup();
    const address = report.blocks[0];
    const manual = {field:"rank", format:"full", case:"dative", enabled:true, manual:true};
    address.fields.push(manual);
    config.defaults.address.push(manual);
    const key = S.correction(address.role,manual);
    state.overrides.set(address.id,{source:"staff",id:12});
    state.corrections.set(key,"Тестове звання");
    S.remove(state,report,address);
    const fresh = S.addBlock(state,config,report,"address");
    assert.deepEqual(S.payload(state).overrides,{});
    assert.deepEqual(S.payload(state).corrections,{});
    state.undo();
    assert.notEqual(fresh.id,address.id);
    assert.notEqual(fresh.role,address.role);
    assert.deepEqual(S.payload(state).overrides,{[address.id]:{source:"staff",id:12}});
    assert.deepEqual(S.payload(state).corrections,{[key]:"Тестове звання"});
});
test("undo of a removed report keeps its IDs and linked signature distinct from a new report", () => {
    const {state,config,report} = setup(true);
    const next = S.addReport(state,config);
    const sign = next.blocks.find(b=>b.type==="signature");
    S.remove(state,report);
    const fresh = S.addReport(state,config);
    state.undo();
    const items = [...state.layout.reports,...S.blocks(state)];
    assert.equal(new Set(items.map(item=>item.id)).size,items.length);
    assert.equal(new Set(S.addresses(state).map(a=>a.role)).size,3);
    assert.equal(S.signer(state,next,sign),report.blocks[0].role);
    assert.equal(S.signer(state,fresh,fresh.blocks.find(b=>b.type==="signature")),next.blocks[0].role);
});
test("block order, limits, approval, exact undo of paragraphs", () => {
    const {state,config,report} = setup();
    const approval = S.addBlock(state,config,report,"approval");
    assert.ok(S.move(report.blocks,3,2));
    assert.equal(report.blocks[2],approval);
    assert.equal(S.move(report.blocks,0,-1),false);
    assert.equal(S.move(report.blocks,0,4),false);
    S.remove(state,report,report.blocks[1]);
    state.undo();
    assert.deepEqual(report.blocks[1],config.layout.reports[0].blocks[1]);
    assert.throws(()=>S.addBlock(state,{...config,maxBlocks:4},report,"body"));
});
test("next signature links to the prior address even after reordering, deletion and undo", () => {
    const {state,config,report} = setup();
    const next = S.addReport(state,config);
    const sign = next.blocks.find(b=>b.type==="signature"), address = report.blocks[0];
    assert.deepEqual(sign.source,{kind:"address",report_id:report.id,block_id:address.id});
    S.move(report.blocks,0,2);
    assert.equal(S.signer(state,next,sign),address.role);
    assert.notEqual(next.blocks[0].role,address.role);
    assert.equal(S.remove(state,report,address),1);
    assert.equal(S.signer(state,next,sign),next.author);
    state.undo();
    assert.equal(S.signer(state,next,sign),address.role);
    sign.source = {kind:"person",role:"Інший"};
    assert.equal(S.signer(state,next,sign),"Інший");
    assert.equal(S.addresses(state)[0],address);
    assert.deepEqual(S.roles(state),["Автор","Інший"]);
});
test("field options follow server catalog and one-off manual text never enters layout", () => {
    const {state,report} = setup();
    const field = S.fieldFor({fields:{newcode:{formats:{plain:{cases:[]}}}}},"newcode","address");
    assert.equal(field.case,"");
    field.manual = true;
    report.blocks[0].fields.push(field);
    const key = S.correction("Адресат",field);
    state.corrections.set(key,"Тимчасове");
    assert.equal(S.payload(state).corrections[key],"Тимчасове");
    assert.ok(!JSON.stringify(state.layout).includes("Тимчасове"));
    S.clearRole(state,"Адресат");
    assert.deepEqual(S.payload(state).corrections,{});
});
test("drag and keyboard share the 30–70 percent interval", () => {
    assert.deepEqual([-5,30,45.6,50,70,112].map(S.split),[30,30,46,50,70,70]);
});

test("each added report has a single independent mandatory heading", () => {
    const {state,config} = setup();
    const first = S.addReport(state,config);
    assert.deepEqual(first.blocks.map(b=>b.type),["address","title","body","signature","approval"]);
    const title = first.blocks[1];
    assert.equal(title.text,"РАПОРТ");
    title.text = "Заява";
    assert.throws(()=>S.addBlock(state,config,first,"title"),/заголовок/);
    S.remove(state,first,title);
    assert.equal(first.blocks[1],title);
    const second = S.addReport(state,config);
    assert.equal(second.blocks[1].text,"РАПОРТ");
    assert.equal(S.payload(state).layout.reports[1].blocks[1].text,"Заява");
});
