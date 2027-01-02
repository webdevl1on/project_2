const {test}=require('node:test');const assert=require('node:assert/strict');
const {choice}=require('../../app/static/js/geo_suggest.js');
const places=[{id:1,name:'Іванівка'},{id:2,name:'Іванівка'},{id:3,name:'Іванівське'}];
test('the highlighted suggestion always wins',()=>assert.equal(choice(places,2,'Іванівка').id,3));
test('one exact name wins over an earlier partial one',()=>assert.equal(choice([{id:4,name:'Львівка'},{id:5,name:'Львів'}],-1,' львів ').id,5));
test('equal names are never guessed between',()=>assert.equal(choice(places,-1,'Іванівка'),null));
test('otherwise the first suggestion is taken; an empty list gives nothing',()=>{assert.equal(choice(places,-1,'Іва').id,1);assert.equal(choice([],-1,'Іва'),null);});
