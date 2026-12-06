const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
class Element {
  constructor() { this.children = []; this.style = {}; this.value = ''; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  get lastElementChild() { return this.children.at(-1); }
}
const nodes = new Map();
global.document = {createElement: () => new Element(), createTextNode: s => s};
global.HTMLElement = class {
  attachShadow() { this.shadowRoot = {querySelector: k => { if (!nodes.has(k)) nodes.set(k, new Element()); return nodes.get(k); }}; }
};
const classes = {};
global.customElements = {get: k => classes[k], define: (k,v) => classes[k] = v};
vm.runInThisContext(fs.readFileSync(path.join(__dirname, '../custom_components/print_registry/frontend/print-registry-card.js'), 'utf8'));
const card = new classes['print-registry-card']();
card.setConfig({type:'custom:print-registry-card'});
const body = nodes.get('tbody');
assert.equal(body.children[0].children[0].textContent, 'Wczytywanie historii…');
card.rows = [];
card.draw();
assert.equal(body.children[0].children[0].textContent, 'Brak pasujących wydruków.');
card.rows = [{id:'1',filename:'sample.gcode',status:'completed',materials:[],pause_stats:{pauses:2,automatic:1,manual:0,unattributed:1,attempts:1,blocked:0,pause_seconds:10}}];
card.printers = [];
card.draw();
assert.equal(body.children.length, 1);
assert.equal(body.children[0].lastElementChild.children[0].children[0].textContent, 'Pauzy: 2');
nodes.get('input').value = 'no match';
card.draw();
assert.equal(body.children[0].children[0].textContent, 'Brak pasujących wydruków.');
console.log('History card: loading, empty, pause statistics and filtered-empty scenarios passed');
