import assert from "node:assert/strict";
import { chromium } from "playwright";
import { listMcpAppResources, readMcpAppResource } from "../lib/mcp/apps";

async function main() {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    page.on("pageerror", error => console.error(error));
    page.setDefaultTimeout(5000);
    const html = readMcpAppResource(listMcpAppResources()[0].uri).contents[0].text;
    await page.setContent('<iframe title="card"></iframe>');
    await page.evaluate(() => { (window as any).__name = (value: unknown) => value; });
    await page.evaluate((source) => {
      const frame = document.querySelector('iframe')!;
      (window as any).calls = [];
      window.addEventListener('message', event => {
        const msg = event.data;
        (window as any).calls.push(msg);
        const reply = (result: unknown) => frame.contentWindow!.postMessage({jsonrpc:'2.0',id:msg.id,result},'*');
        if (msg.method === 'ui/initialize') reply({protocolVersion:'2026-01-26',hostCapabilities:{},hostInfo:{name:'fixture',version:'1'}});
        if (msg.method === 'ui/notifications/initialized') {
          frame.contentWindow!.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{structuredContent:{ok:true,result:{reference:{id:'v1',lineageId:'r1',updatedAt:'3',title:'<img src=x onerror=alert(1)>',storyLineageId:'s1'}}},_meta:{papyrus:{view:'reference',availableCommands:['references approve','references reject','stories evidence list','stories procedure show']}}}},'*');
        }
        if (msg.method === 'tools/call') {
          const tool = msg.params.name, argv = msg.params.arguments.argv, words = argv.join(' ');
          if (tool === 'papyrus_write' && words.startsWith('references approve')) reply({isError:true,structuredContent:{ok:false,error:{code:'stale_revision',message:'Changed',usage:'papyrus references approve <id>'}}});
          else if (tool === 'papyrus' && words.startsWith('references show')) reply({structuredContent:{ok:true,result:{reference:{id:'v2',lineageId:'r1',updatedAt:'4',title:'Refreshed'}}},_meta:{papyrus:{view:'reference',availableCommands:['references approve','references reject']}}});
          else if (tool === 'papyrus' && words.startsWith('stories show')) reply({structuredContent:{ok:true,result:{story:{id:'s1v1',lineageId:'s1',title:'Story'}}},_meta:{papyrus:{view:'story',availableCommands:['stories evidence list','stories procedure show']}}});
          else if (tool === 'papyrus' && words.startsWith('stories evidence list')) reply({structuredContent:{ok:true,result:{evidence:[{referenceLineageId:'r1'}]}}});
          else if (tool === 'papyrus' && words.startsWith('stories procedure show')) reply({structuredContent:{ok:true,result:{procedure:{stage:'draft'}}}});
          else reply({isError:true,structuredContent:{ok:false,error:{code:'unexpected',message:'Unexpected call ' + tool + ' ' + words,usage:''}}});
        }
      });
      frame.srcdoc = source;
    }, html);
    const frame = page.frameLocator('iframe');
    await frame.getByRole('heading', {name:'<img src=x onerror=alert(1)>'}).waitFor();
    assert.equal(await frame.locator('img').count(), 0);
    await frame.getByRole('button',{name:'Open story'}).click();
    await frame.getByRole('heading',{name:'Story',exact:true}).waitFor();
    await frame.getByRole('button',{name:'Evidence'}).click();
    await frame.getByRole('heading',{name:'Evidence'}).waitFor();
    await frame.getByRole('button',{name:'Next step'}).click();
    await frame.getByRole('heading',{name:'Next step'}).waitFor();
    await frame.getByRole('button',{name:'Back'}).click();
    await frame.getByRole('button',{name:'Accept'}).click();
    await frame.getByRole('heading',{name:'Refreshed'}).waitFor();
    assert.match(await frame.locator('#status').innerText(), /changed/i);
    const calls = await page.evaluate(() => (window as any).calls);
    const decision = calls.find((x: any) => x.method === 'tools/call' && x.params.name === 'papyrus_write');
    assert.deepEqual(decision.params, {name:'papyrus_write',arguments:{argv:['references','approve','r1','--version-id=v1','--revision=3']}});
    assert.ok(calls.some((x: any) => x.params?.name === 'papyrus' && x.params.arguments.argv.join(' ') === 'references show r1'));
    assert.deepEqual(calls.filter((x: any) => x.method === 'tools/call').map((x: any) => x.params.name).filter((name: string) => name !== 'papyrus' && name !== 'papyrus_write'), []);
    assert.doesNotMatch(JSON.stringify(calls), /Bearer|authorization/i);
    // A result that is neither a Story nor a Reference leaves no card behind.
    const quietPage = await browser.newPage();
    quietPage.setDefaultTimeout(5000);
    await quietPage.setContent('<iframe title="quiet card"></iframe>');
    await quietPage.evaluate(() => { (window as any).__name = (value: unknown) => value; });
    await quietPage.evaluate((source) => {
      const frame = document.querySelector('iframe')!;
      (window as any).calls = [];
      window.addEventListener('message', event => {
        const msg = event.data; (window as any).calls.push(msg);
        const reply = (result: unknown) => frame.contentWindow!.postMessage({jsonrpc:'2.0',id:msg.id,result},'*');
        if (msg.method === 'ui/initialize') reply({protocolVersion:'2026-01-26',hostCapabilities:{},hostInfo:{name:'fixture',version:'1'}});
        if (msg.method === 'ui/notifications/initialized') frame.contentWindow!.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{structuredContent:{ok:true,result:{text:'help'}}}},'*');
      });
      frame.srcdoc = source;
    }, html);
    await quietPage.waitForFunction(() => (window as any).calls.some((x: any) => x.method === 'ui/notifications/size-changed'));
    const quietFrame = quietPage.frameLocator('iframe');
    assert.equal(await quietFrame.getByRole('heading').count(), 0);
    assert.equal(await quietFrame.getByRole('button').count(), 0);
    assert.equal(await quietFrame.locator('main').isHidden(), true);
    assert.deepEqual((await quietPage.evaluate(() => (window as any).calls)).find((x: any) => x.method === 'ui/notifications/size-changed').params, {height:0});
    await quietPage.close();
    const storyHtml = html;
    const reviewPage = await browser.newPage();
    reviewPage.setDefaultTimeout(5000);
    reviewPage.on("pageerror", error => console.error(error));
    await reviewPage.setContent('<iframe title="review card"></iframe>');
    await reviewPage.evaluate(() => { (window as any).__name = (value: unknown) => value; });
    await reviewPage.evaluate((source) => {
      const frame = document.querySelector('iframe')!; let revision = 'r1'; let answers = 0;
      (window as any).calls = [];
      window.addEventListener('message', event => {
        const msg = event.data; (window as any).calls.push(msg);
        const reply = (result: unknown) => frame.contentWindow!.postMessage({ jsonrpc:'2.0', id:msg.id, result }, '*');
        if (msg.method === 'ui/initialize') reply({ protocolVersion:'2026-01-26', hostCapabilities:{}, hostInfo:{name:'fixture',version:'1'} });
        if (msg.method === 'ui/notifications/initialized') {
          frame.contentWindow!.postMessage({jsonrpc:'2.0',method:'ui/notifications/tool-result',params:{structuredContent:{ok:true,result:{story:{id:'v1',lineageId:'s1',title:'Story',updatedAt:'date-1',revision:'opaque-revision'}}},_meta:{papyrus:{view:'story',availableCommands:['reviews list','reviews answer','stories set-rating']}}}},'*');
        }
        if (msg.method === 'tools/call') {
          const tool = msg.params.name, argv = msg.params.arguments.argv, words = argv.join(' ');
          const commands = {papyrus:{view:'story',availableCommands:['reviews list','reviews answer','stories set-rating']}};
          if (tool === 'papyrus_write' && words.startsWith('stories set-rating')) reply({structuredContent:{ok:true,result:{story:{id:'v1',lineageId:'s1',title:'Story',revision:'opaque-revision'}}}});
          else if (tool === 'papyrus' && words.startsWith('stories show')) reply({structuredContent:{ok:true,result:{story:{id:'v1',lineageId:'s1',title:'Story',revision:'next-revision'}}},_meta:commands});
          else if (tool === 'papyrus' && words.startsWith('reviews list')) reply({structuredContent:{ok:true,result:{reviews: [
            {id:'review-1',state:'open',raisedBy:'editor',mode:'soft_review',updatedAt:revision,reason:'Check'},
            {id:'publish',state:'open',raisedBy:'publish-gate',mode:'hard_gate',updatedAt:'g1',reason:'Publish gate'},
            {id:'missing',state:'open',raisedBy:'editor',mode:'soft_review',reason:'Missing revision'},
          ]}}});
          else if (tool === 'papyrus_write' && words.startsWith('reviews answer')) {
            if (++answers === 1) { revision = 'r2'; reply({isError:true,structuredContent:{ok:false,error:{code:'stale_revision',message:'Changed',usage:'papyrus reviews answer <id>'}}}); }
            else reply({structuredContent:{ok:true,result:{review:{id:'review-1',state:'answered'}}}});
          }
          else reply({isError:true,structuredContent:{ok:false,error:{code:'unexpected',message:'Unexpected call ' + tool + ' ' + words,usage:''}}});
        }
      }); frame.srcdoc = source;
    }, storyHtml);
    const reviewFrame = reviewPage.frameLocator('iframe');
    await reviewFrame.getByRole('button',{name:'Rate 4 stars'}).click();
    await reviewFrame.getByText('Saved.').waitFor();
    await reviewFrame.getByRole('button',{name:'Reviews'}).click();
    await reviewFrame.getByRole('heading',{name:'Reviews'}).waitFor();
    assert.equal(await reviewFrame.getByRole('button',{name:'Accept'}).count(), 1);
    await reviewFrame.getByRole('button',{name:'Accept'}).click();
    await reviewFrame.getByText(/This review changed/).waitFor();
    await reviewFrame.getByRole('button',{name:'Add a note'}).click();
    await reviewFrame.getByLabel('Add a note for the requester (optional)').fill('Looks good');
    await reviewFrame.getByRole('button',{name:'Accept'}).click();
    await reviewFrame.getByText('Saved.').waitFor();
    const reviewCalls = await reviewPage.evaluate(() => (window as any).calls);
    const rating = reviewCalls.find((x: any) => x.method === 'tools/call' && x.params.arguments.argv.slice(0, 2).join(' ') === 'stories set-rating');
    assert.deepEqual(rating.params, {name:'papyrus_write',arguments:{argv:['stories','set-rating','s1','--version-id=v1','--revision=opaque-revision','--stars=4']}});
    const answers = reviewCalls.filter((x: any) => x.method === 'tools/call' && x.params.arguments.argv.slice(0, 2).join(' ') === 'reviews answer');
    assert.deepEqual(answers.map((x: any) => [x.params.name, x.params.arguments.argv]), [
      ['papyrus_write', ['reviews','answer','review-1','--revision=r1','--decision=approve']],
      ['papyrus_write', ['reviews','answer','review-1','--revision=r2','--decision=approve','--feedback=Looks good']],
    ]);
    await reviewPage.close();
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
