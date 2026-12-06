// Run from the checkout with the app's Playwright installation. An optional output
// directory captures the view selector in both themes and at both review sizes.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const appRequire = createRequire(path.resolve('app/package.json'));
const { chromium } = process.env.PW ? require(process.env.PW) : appRequire('playwright');
const url = pathToFileURL(path.resolve('docs/app/editor-v2/mockup/index.html')).href;

async function interactions(page) {
  const click = action => page.locator('[data-act="' + action + '"]:visible').first().click();
  const view = name => page.selectOption('#scene', name);
  const close = () => click('close');
  const read = selector => page.locator(selector).innerText();
  const bodyKey = async key => {
    await page.locator('body').click({ position: { x: 2, y: 2 } });
    await page.keyboard.press(key);
  };
  await page.goto(url);
  assert.match(await read('#review'), /An eighth note short/);
  const init = await page.evaluate(() => scoreXML());
  await page.locator('#staff [data-note="2"][data-member="0"]').last().click();
  assert.equal(await page.evaluate(() => selected), 2);
  // Hit the actual linked source head, transforming its page box through the SVG.
  const point = await page.evaluate(() => {
    const m = cell().marks.find(a => a[0] === notes()[3].heads[0].anchor);
    const pt = new DOMPoint((m[2]+m[4])/2, (m[3]+m[5])/2).matrixTransform($('scan').getScreenCTM());
    return { x: pt.x, y: pt.y };
  });
  await page.mouse.click(point.x,point.y);
  assert.equal(await page.evaluate(() => selected),3);
  for (const [digit, name] of ['Whole','Half','Quarter','Eighth','Sixteenth','Thirty-second'].entries()) {
    await page.getByRole('button',{name,exact:true}).click();
    assert.equal(await page.evaluate(() => current().val),digit);
  }
  await bodyKey('3');
  await bodyKey('.');
  assert.match(await read('#review'),/sixteenth note short/i);
  await bodyKey('ArrowUp');
  await click('flat');
  assert.match(await read('.noteName'), /♭/);
  await bodyKey('s');
  assert(await page.evaluate(() => current().stacc));
  await click('more');
  await click('rest');
  assert.equal(await page.evaluate(() => current().heads.length),0);
  await click('insertRest');
  await click('insertNote');
  await click('delete');
  await click('voice');
  assert.equal(await page.locator('.voiceRow').count(),2);
  await click('undo');
  assert.equal(await page.locator('.voiceRow').count(),1);
  await click('redo');
  assert.equal(await page.locator('.voiceRow').count(),2);
  await view('tie');
  assert(await page.evaluate(() => current().tie === nextEvent(current()).e.id));
  await click('tie');
  assert.equal(await page.evaluate(() => Boolean(current().tie)),false);
  await view('tupletStart');
  await click('triplet');
  assert.equal(await page.evaluate(() => notes().filter(e=>e.triplet).length),3);
  assert.match(await page.evaluate(() => scoreXML()), /<actual-notes>3/);
  await view('notes');
  await click('checkHere');
  assert.match(await read('#progress'), /1\/12 checked/);
  await bodyKey('4');
  assert.match(await read('#progress'), /0\/12 checked/);
  await click('undo');
  assert.match(await read('#progress'), /1\/12 checked/);
  await click('range');
  await page.selectOption('#rangeChoice','0');
  assert.match(await read('#sheetBody'),/2 bars change · 1 checks reopen/);
  await click('applyRange');
  assert.deepEqual(await page.evaluate(()=>row().map(c=>c.sig.key)),[-1,0,0]);
  assert.match(await read('#progress'), /0\/12 checked/);
  await click('undo');
  assert.deepEqual(await page.evaluate(()=>row().map(c=>c.sig.key)),[-1,-1,-1]);
  assert.match(await read('#progress'), /1\/12 checked/);
  for (const name of ['clef','time']) {
    await click('range');
    await click('range-'+name);
    await page.selectOption('#rangeChoice',name==='time'?'2/4':'Bass');
    await click('applyRange');
    if(name==='time')assert.match(await read('#review'),/over/);
    await click('undo');
  }
  await bodyKey('Enter');
  assert.match(await read('#bar'),/15/);
  await bodyKey('Enter');
  assert.match(await read('#bar'),/15/);
  await view('doubtful');
  assert.match(await read('#review'),/different beat|staff|reason/i);
  await view('dense');
  assert.equal(await page.evaluate(()=>rows().length),18);
  await click('parts');
  await click('rename17');
  await page.fill('#partName','Bass <section>');
  await page.press('#partName','Enter');
  await click('openPart17');
  assert.match(await read('#part'),/Bass <section>/);
  assert.match(await read('#bar'),/Bar 2/);
  await page.selectOption('#order','system');
  await click('next');
  assert.match(await read('#bar'),/Bar 3/);
  assert.match(await read('#part'),/Flute 1/);
  await view('mark');
  await page.selectOption('#markClass','notehead.half');
  await click('saveMark');
  assert.match(await read('#panel'),/Your mark · Open notehead/);
  await click('draw');
  const r = await page.locator('#scan').boundingBox();
  await page.mouse.move(r.x+r.width*.45,r.y+r.height*.55);
  await page.mouse.down();
  await page.mouse.move(r.x+r.width*.49,r.y+r.height*.60);
  await page.mouse.up();
  await click('saveMark');
  assert.match(await read('#panel'),/Your mark/);
  await click('later');
  assert.equal(await page.locator('#sheet img').count(),2);
  await close();
  await click('line');
  const before = await page.evaluate(()=>cell().box[2]);
  await click('nudgeL');
  await click('applyLine');
  assert.notEqual(await page.evaluate(()=>cell().box[2]),before);
  await click('undo');
  assert.equal(await page.evaluate(()=>cell().box[2]),before);
  await view('notes');
  await click('play');
  await page.waitForFunction(()=>playing?.nodes.length === 5 && !!document.querySelector('.sounding'));
  await click('play');
  assert.equal(await page.evaluate(()=>playing),null);
  for (const scope of ['lead','ensemble']) {
    await click('audio');
    await click('listen-'+scope);
    await page.waitForFunction(()=>playing?.nodes.length>5);
    await click('nextNote');
    await bodyKey('4');
    assert.equal(await page.evaluate(()=>playing),null);
  }
  await view('notes');
  assert.equal(await page.evaluate(()=>scoreXML()),init);
  await view('progress');
  assert.match(await read('#sheetBody'),/About \d+ min left/);
  await close();
  await click('export');
  const download=page.waitForEvent('download');
  await click('download');
  const file=await download;
  const xml=await fs.readFile(await file.path(),'utf8');
  assert.match(xml,/scorista-review/);
  assert.equal((xml.match(/<measure number=/g)||[]).length,12);
  assert.match(xml,/doubtful/);
  // Compare the actual engraved ink. Moving a focus outline or changing the
  // inspector alone must never pass a correction test.
  for(const sample of ['value','artic','tie','pitch','insert','deleted']){
    await view(sample);
    const changed=await page.locator('#staff .plate > g').innerHTML();
    await click('undo');
    const before=await page.locator('#staff svg').innerHTML();
    assert.ok(!before.includes(changed),'Engraving should change for '+sample);
  }
  await view('notes');
  await click('moreZoom');
  assert.match(await read('#fit'),/150%/);
  await click('fit');
  assert.match(await read('#fit'),/Fit/);
  await view('end');
  const endCount=await read('#progress');
  await bodyKey('Enter');
  assert.equal(await read('#progress'),endCount);
  await view('reasons');
  assert.match(await read('#sheetBody'),/A stem has no notehead/);
  await close();
  return 'Note and scan selection, musical edits, review, range undo, part names, marks, audio and MusicXML download passed.';
}

// Inspect the computed foreground against its nearest opaque surface, including
// small labels inside buttons. The paper has its own palette in both themes.
function textContrast() {
  const root=document.querySelector('dialog[open]') || document.body;
  const rgb=color => color.match(/[\d.]+/g).map(Number);
  const luminance=channels => channels.slice(0,3).map(v=>{
    const c=v/255;return c<=.04045?c/12.92:((c+.055)/1.055)**2.4;
  }).reduce((sum,value,i)=>sum+value*[.2126,.7152,.0722][i],0);
  let min=Infinity;
  for(const el of root.querySelectorAll('button,select,input,label,p,span,div,kbd,h1,h2,h3,strong,small')){
    if(!el.getBoundingClientRect().width || el.closest(':disabled,svg') || ![...el.childNodes].some(n=>n.nodeType===3 && n.textContent.trim()) && !el.matches('select,input'))continue;
    const style=getComputedStyle(el),fg=rgb(style.color);
    let node=el,bg;
    while(node){
      const color=rgb(getComputedStyle(node).backgroundColor);
      if(color[3]!==0){bg=color;break}
      node=node.parentElement;
    }
    if(!bg)continue;
    const opacity=Number(style.opacity);
    const a=luminance(fg.map((v,i)=>opacity*v+(1-opacity)*bg[i])),b=luminance(bg);
    const ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    if(ratio<4.5)throw new Error('Text contrast '+ratio.toFixed(2)+' for '+el.outerHTML.slice(0,120));
    min=Math.min(min,ratio);
  }
  return min;
}

async function captures(page, dir) {
  await fs.mkdir(dir,{recursive:true});
  await page.goto(url);
  const scenes = await page.locator('#scene option').evaluateAll(options=>options.map(o=>o.value));
  let count=0, minimum=Infinity;
  for (const [width,height] of [[1440,900],[1100,700]]) {
    await page.setViewportSize({width,height});
    for (const theme of ['light','dark']) {
      const currentDark=await page.locator('html').evaluate(el=>el.classList.contains('dark'));
      if(currentDark !== (theme==='dark'))await page.locator('#theme').click();
      for (const scene of [...scenes,'haydn','all-parts-playing','lead-in-playing']) {
        if(scene==='haydn')await page.selectOption('#example','scan');
        else if(scene.endsWith('-playing')){
          await page.selectOption('#scene','notes');
          await page.locator('#audioOptions').click();
          await page.locator('[data-act="listen-'+(scene.startsWith('all')?'ensemble':'lead')+'"]').click();
        }else await page.selectOption('#scene',scene);
        if(scene==='playing'||scene.endsWith('-playing')){
          await page.waitForFunction(()=>playing && audioContext.currentTime>playing.start+.10);
        }
        if(scene==='reasons')assert.match(await page.locator('#sheetBody').innerText(),/eighth note short/i);
        await page.evaluate(()=>Promise.all([...document.images].map(im=>im.decode())));
        await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
        const issues=await page.evaluate(()=>{
          const surface=$('sheet').open?$('sheet'):document.body;
          const problems=[];
          for(const el of surface.querySelectorAll('button,select,input')){
            const r=el.getBoundingClientRect();if(!r.width||!r.height)continue;
            if(r.width<24||r.height<24)problems.push([el.outerHTML.slice(0,100),r.width,r.height]);
          }
          if(document.documentElement.scrollWidth>innerWidth)problems.push('horizontal page overflow');
          return problems;
        });
        minimum=Math.min(minimum,await page.evaluate(textContrast));
        assert.deepEqual(issues,[],width+' '+theme+' '+scene);
        await page.screenshot({path:path.join(dir,width+'x'+height+'-'+theme+'-'+scene+'.png')});
        count++;
        if(await page.locator('#sheet').evaluate(el=>el.open))await page.keyboard.press('Escape');
        if(await page.evaluate(()=>!!playing))await page.locator('#play').click();
      }
    }
  }
  console.log('Minimum measured text contrast '+minimum.toFixed(2)+':1.');
  console.log(count+' offline screenshots. All visible controls measured at least 24 × 24 CSS pixels.');
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME,args:['--disable-dev-shm-usage']});
  try {
    const page=await browser.newPage({viewport:{width:1100,height:700},offline:true});
    page.setDefaultTimeout(6000);
    const errors=[],external=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',req=>{if(/^https?:/.test(req.url()))external.push(req.url())});
    console.log(await interactions(page));
    if(process.argv[2])await captures(page,process.argv[2]);
    assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
