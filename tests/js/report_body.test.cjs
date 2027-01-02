const test = require("node:test");
const assert = require("node:assert/strict");
const B = require("../../app/static/js/report_body.js");
const S = require("../../app/static/js/report_state.js");
const text = text => ({type:"text",text});
const field = code => ({type:"field",field:code,format:"full",case:"nominative",register:"keep"});
const body = paragraphs => ({id:"b",type:"body",single_person:true,role:"Автор",paragraphs});

test("plain text and indivisible controls round-trip with empty paragraphs and literal markup", () => {
    const paragraphs = [[text("  п’ять — «Київ» <i>  "),field("rank"),field("name")],[],[text("  'ʼ😀")],[]];
    assert.deepEqual(B.paragraphs(B.units(paragraphs)),paragraphs);
    const pasted = B.replace(body([[]]),0,0,"1\n\n2\r\n3");
    assert.deepEqual(pasted.paragraphs,[[text("1")],[],[text("2")],[text("3")]]);
    assert.equal(pasted.cursor,6);
});
test("insert at either boundary and between adjacent fields, delete a field as one unit", () => {
    const a=field("rank"), b=field("name"), c=field("position");
    const source=body([[a,b]]);
    for (const [i,result] of [[0,[c,a,b]],[1,[a,c,b]],[2,[a,b,c]]]) {
        const next=B.replace(source,i,i,c);
        assert.deepEqual(next.paragraphs,[result]);
        assert.equal(next.cursor,i+1);
        assert.deepEqual(B.replace(next,i,i+1,"").paragraphs,source.paragraphs);
    }
    const joined=B.replace(body([[text("Я "),a],[b,text(".")]]),2,5,"");
    assert.deepEqual(joined.paragraphs,[[text("Я .")]]);
});
test("a person change is explicit, keeps numbering stable and omits unused people from requests", () => {
    const block=body([[field("name"),field("name")]]);
    const layout={reports:[{id:"one",author:"Автор",blocks:[block]}]};
    B.assign(block,false);
    assert.ok(!("role" in block));
    const second=B.fields(block)[1];
    second.role="Інша особа";
    assert.deepEqual(B.bodyRoles(layout),["Автор","Інша особа"]);
    assert.ok(B.inUse(layout,second.role));
    const state=S.start({layout,editing:false});
    state.people.set(second.role,{id:9});
    state.corrections.set(S.correction(second.role,second),"Тест");
    assert.deepEqual(S.payload(state).corrections,{"Інша особа:name:full:nominative":"Тест"});
    assert.ok(S.clearRole(state,second.role));
    assert.deepEqual(S.payload(state).corrections,{});
    B.assign(S.blocks(state)[0],true,"Автор");
    assert.deepEqual(S.payload(state).people,{});
    assert.ok(!B.inUse(state.layout,second.role));
    assert.deepEqual(S.blocks(state)[0].paragraphs,[[field("name"),field("name")]]);
});
test("changing format keeps only the case and register supported by the new choice", () => {
    const catalog={fields:{position:{formats:{
        full:{cases:["nominative","dative"],registers:["keep","upper"]},
        short:{cases:[],registers:["keep"]}
    }}}};
    const f=B.createField(catalog,"position","full",{case:"dative",register:"upper"});
    assert.equal(f.case,"dative");
    const next=B.createField(catalog,"position","short",f);
    assert.equal(next.case,"");
    assert.equal(next.register,"keep");
});

test("a regular full name stays editable even when caps sorts first in the catalog", () => {
    const catalog={fields:{full_name:{formats:{
        caps:{cases:["nominative"],registers:["keep"]},
        full:{cases:["nominative"],registers:["keep","first","upper","lower"]}
    }}}};
    assert.equal(B.createField(catalog,"full_name").format,"full");
    assert.equal(B.createField(catalog,"full_name","caps").format,"caps");
});
