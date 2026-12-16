// One network-blocked headless browser. No owner text is opened or printed.
'use strict';
const {chromium}=require('playwright-core');
const {pathToFileURL}=require('node:url'),fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const [input,mode='fixture',out]=process.argv.slice(2);
if(!input||process.execArgv.length||process.env.NODE_OPTIONS||!['fixture','owner'].includes(mode))throw Error('arguments');
if(out&&mode!=='fixture')throw Error('screenshots restricted to synthetic fixtures');
process.umask(0o077);
let browser;
async function run(){
  browser=await chromium.launch({executablePath:process.env.CHROME_BIN,headless:true,
    args:['--disable-background-networking','--disable-component-update','--no-first-run']});
  const p=await browser.newPage({viewport:{width:1450,height:980},serviceWorkers:'block'});
  p.setDefaultTimeout(4000);
  const errors=[];let network=0;
  p.on('pageerror',e=>errors.push(e.name));
  await p.route(/^https?:/,route=>{network++;return route.abort()});
  await p.goto(pathToFileURL(path.resolve(input)).href,{waitUntil:'load',timeout:13000});
  const rows=p.locator('#list .row'),summary=p.locator('#summary');
  await rows.first().waitFor();
  const amount=()=>summary.textContent().then(t=>Number(t.split(' ')[0].replaceAll(',','')));
  const all=await amount();
  assert.ok(all>0);
  const within=async()=>{assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true)};
  await within();
  if(mode==='fixture'){
    assert.equal(all,7);
    const filter=spec=>p.locator('#search').fill('hpt1:'+spec+':'+'a'.repeat(64));
    await filter('research:q:all:physics:all:1');
    assert.equal(await amount(),1);
    assert.equal(await p.locator('#subject').inputValue(),'physics');
    await filter('research:q:all:all:same-review:1');
    assert.equal(await p.locator('#then').inputValue(),'review');
    assert.equal(await p.locator('#narrow').inputValue(),'same');
    await filter('research:all:all:all:also-explain:1');
    assert.equal(await p.locator('#also').inputValue(),'explain');
    await filter('research:q:Mind:all:all:1');
    assert.equal(await p.locator('#area').inputValue(),'Mind');
    await filter('research:q:all:physics:all:2');
    assert.equal(await amount(),1);
    assert.match(await p.locator('#selectionStatus').textContent(),/input count differs/);
    await p.locator('#search').fill('hpt1:research:q:all:physics:all:1:'+'b'.repeat(64));
    assert.match(await p.locator('#selectionStatus').textContent(),/different edition/);
    assert.equal(await p.locator('#area').inputValue(),'Mind');
    await p.locator('#clear').click();
    if(out)await p.screenshot({path:out+'-desktop.jpg',quality:76});
  }else{
    assert.ok(all>100);
    await p.locator('#next').click();
    assert.ok(await p.locator('#prev').isEnabled());
    await p.locator('#prev').click();
  }
  await p.locator('#activity').selectOption('research');const research=await amount();
  assert.ok(research>0&&research<all);
  await p.locator('#role').selectOption('q');
  await p.locator('#subject').selectOption('physics');
  if(mode==='fixture')assert.equal(await amount(),1);
  assert.ok(await amount()>0);
  await rows.first().focus();
  await p.keyboard.press('Enter');
  assert.equal(await rows.first().getAttribute('aria-pressed'),'true');
  const lookup=await p.locator('#selected-id').textContent();
  assert.ok(await p.locator('#inspect details.divider code').first().textContent().then(s=>s.includes(' read '+lookup+' --replies')));
  await p.getByRole('button',{name:'Follow conversation'}).click();
  if(mode==='fixture')assert.equal(await amount(),2);
  await p.locator('#threadClose').click();
  assert.equal(await p.locator('#role').inputValue(),'q');
  await p.locator('#search').fill('not-a-known-fixture-or-term-64163');
  assert.equal(await amount(),0);
  await p.locator('#clear').click();
  assert.equal(await amount(),all);
  await p.locator('#search').fill(lookup);
  assert.equal(await amount(),1);
  await p.setViewportSize({width:375,height:830});
  await rows.first().click();await within();
  if(mode==='fixture'){
    if(out)await p.screenshot({path:out+'-mobile.jpg',quality:76});
    const reply={id:'a',role:'assistant',model:'gpt-6.1-sol',ordinal:1,phase:'final_answer',text:'A prism changes direction'};
    const packet={id:lookup,schema:'hapa.owner-turn/2',edition:'a'.repeat(64),user:{role:'user',text:'How does refraction work?'},
      replyCount:1,replies:[reply],interpretations:[{id:'synthetic',source:'prism',lane:'sol',basis:'linked',
        text:'🌈 <style>not markup</style>',chapter:'',revision:''}]};
    const load=x=>p.locator('#load').setInputFiles({name:'sample.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(x))});
    for(const edited of [{id:'invalid'},{user:{role:'user',text:'<style>not markup</style>'}},
        {replies:[{...reply,text:'A different answer.'}]},{replies:[{...reply,id:'elsewhere'}]},
        {replies:[]},{interpretations:[{lane:'extra',text:'invented'}]}]){
      await load({...packet,...edited});
      await p.locator('#message').filter({hasText:'does not match'}).waitFor();
      assert.equal(await p.locator('#unsealed').count(),0)
    }
    await load(packet);
    await p.locator('#unsealed').waitFor();
    assert.ok((await p.locator('#unsealed').textContent()).includes('🌈 <style>not markup</style>'));
    assert.equal(await p.locator('#unsealed style').count(),0);
    const reveal=p.getByRole('button',{name:'Research · statement'});
    await reveal.click();
    assert.equal(await p.locator('#unsealed mark').textContent(),'refraction');
    await reveal.click();
    assert.equal(await p.locator('#unsealed mark').count(),0);
    await p.locator('#statement-parts summary').click();
    const parts=p.locator('#statement-parts button');
    assert.equal(await parts.count(),2);
    await parts.first().click();
    assert.equal(await p.locator('#unsealed mark').textContent(),'How does');
    await parts.last().click();
    assert.equal(await p.locator('#unsealed mark').textContent(),'refraction work?');
    await reveal.click();
    assert.equal(await parts.last().getAttribute('aria-pressed'),'false');
    await p.getByRole('button',{name:'Clear loaded text'}).click();
    assert.equal(await p.locator('#unsealed').count(),0);
  }
  await p.locator('#clear').click();
  await p.locator('#activity').selectOption('research');
  await p.locator('#more summary').click();await within();
  await p.locator('#mention').selectOption('inputs');
  if(mode==='fixture')assert.equal(await amount(),1);
  else assert.ok(await amount()<=research);
  await p.locator('#mention').selectOption('');
  await p.locator('#also').selectOption('explain');
  const simultaneous=await amount();
  if(mode==='fixture')assert.equal(simultaneous,1);
  else assert.ok(simultaneous>0&&simultaneous<=research);
  assert.ok(await p.locator('#also option[value=research]').evaluate(e=>e.disabled&&e.matches(':disabled')));
  await p.locator('#also').selectOption('');
  assert.equal(await amount(),research);
  await p.locator('#then').selectOption(mode==='fixture'?'review':'build');
  await p.locator('#narrow').selectOption('same');
  assert.ok(await amount()>0);
  const start=await p.locator('#selected-id').textContent();
  await p.getByRole('checkbox',{name:'Include follow-up'}).check();
  const command=await p.locator('#inspect details.divider code').first().textContent();
  const to=command.split(' read '+start+' ')[1].split(' ')[0];
  assert.ok(to&&!to.startsWith('--')&&to!==start);
  await p.getByRole('button',{name:/Open follow-up/}).click();
  assert.equal(await p.locator('#selected-id').textContent(),to);
  await p.locator('#threadClose').click();
  assert.equal(await p.locator('#narrow').inputValue(),'same');
  await within();
  assert.equal(errors.length,0);
  assert.equal(network,0);
  console.log(JSON.stringify({mode,all,research,simultaneous,keyboardAndPhoneLayout:true,thread:true,followUp:true,id:true,network,errors}));
}
const kill=setTimeout(()=>{if(browser)browser.close().catch(()=>{})},52000);
run().catch(e=>{console.error(e.name+' at '+e.stack.split('\n').find(l=>l.includes('check_skill_explorer.cjs')));process.exitCode=1})
.finally(async()=>{clearTimeout(kill);if(browser)await browser.close()});
