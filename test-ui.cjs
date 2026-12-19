const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
class Node {
  constructor(tag) { this.tag=tag; this.value=""; this.textContent=""; this.children=[]; this.events={}; }
  append(...x){this.children.push(...x);}
  replaceChildren(...x){this.children=x;}
  addEventListener(name,fn){this.events[name]=fn;}
  emit(name){this.events[name]();}
}
const html=fs.readFileSync(__dirname+"/Line-Monitor.html","utf8");
const nodes=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],new Node(m[1])]));
nodes.filter.value="all";
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
vm.runInNewContext(script,{document:{getElementById:id=>nodes[id],createElement:tag=>new Node(tag)},location:{protocol:"file:"}});
const count=id=>nodes[id].children.filter(x=>x.tag==="article").length;
assert.equal(nodes.mode.textContent,"DEMO • SAMPLE DATA");
assert.equal(count("extension"),4);
assert.equal(count("trunk"),3);
nodes.filter.value="attention";nodes.filter.emit("change");
assert.equal(count("extension"),3);
assert.equal(count("trunk"),2);
nodes.search.value="office";nodes.search.emit("input");
assert.equal(count("extension"),1);
assert.equal(count("trunk"),0);
assert.equal(nodes.extension.children[0].children[2].textContent,"Not registered");
console.log("PASS demo banner, initial counts, filter, search and status text (DOM harness)");
