const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const page=fs.readFileSync('index.html','utf8')
const nodes={}
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.classList={toggle(){},add(){},remove(){}};this.handlers={}}
 set id(v){nodes[v]=this}
 append(...nodes){this.children.push(...nodes)}
 replaceChildren(...nodes){this.children=nodes}
 get lastElementChild(){return this.children.at(-1)}
 setAttribute(name,val){this[name]=val}
 getAttribute(name){return this[name]}
 addEventListener(name,fn){this.handlers[name]=fn}
 scrollIntoView(){}
 click(){this.handlers.click?.({preventDefault(){}})}
}
for(const [,id] of page.matchAll(/ id="([\w-]+)"/g))nodes[id]=new Element('div')
const json=page.split('type="application/json">')[1].split('</script>')[0]
nodes['initial-briefing'].textContent=json
nodes.snapshots.textContent=page.split('id="snapshots">')[1].split('</script>')[0]
const snaps=JSON.parse(nodes.snapshots.textContent)
const [e]=JSON.parse(json)
const links=[...page.matchAll(/<a href="#(\w+)">([^<]+)<\/a>/g)].map(([,id,title])=>Object.assign(new Element('a'),{href:'#'+id,title}))
assert.deepEqual(links.map(l=>l.title),['Global','America','Europe','India','Rest of World','Automotive','Electrification'])
const doc={getElementById:id=>nodes[id],createElement:t=>new Element(t),querySelectorAll:s=>s==='.nav a'?links:nodes.sections.children.filter(i=>i.tag==='details'),querySelector:s=>nodes[s.slice(1)]}
const ctx={document:doc,window:{matchMedia:()=>({matches:true})},history:{replaceState(){}},location:{hash:''}}
vm.runInNewContext(page.split('<script>')[1].split('</script>')[0],ctx)
function all(n){return [n,...n.children.flatMap(all)]}
const rows=['sections','market-kpis','auto-kpis','executives'].flatMap(id=>all(nodes[id]))
const stories=rows.filter(n=>n.tag==='article'),kpis=rows.filter(n=>n.className==='kpi')
assert.equal(stories.length,25);assert.equal(kpis.length,21)
assert.deepEqual(stories.map(s=>all(s).find(t=>t.tag==='a').href),e.categories.flatMap(c=>c.stories.map(s=>s.url)))
assert.deepEqual(rows.filter(n=>n.className==='ksource').map(n=>n.href).sort(),snaps[0].kpis.flatMap(k=>[k.url,k.previousUrl]).filter(Boolean).sort())
for(const link of links){link.click();assert(doc.querySelector(link.href).open)}
nodes['toggle-all'].click();assert(doc.querySelectorAll('.section').every(s=>!s.open))
nodes['toggle-all'].click();assert(doc.querySelectorAll('.section').every(s=>s.open))
console.log('Reader checks passed.',kpis.slice(0,3).map(n=>n.children[1].children.map(c=>c.textContent)))
