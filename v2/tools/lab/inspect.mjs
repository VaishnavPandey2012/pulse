// Chrome sees only the captured document and the explicit, bounded asset map.
// Intercept at the browser as well as using a deny-all proxy, including for loopback.
import {createServer} from 'node:net';
import {readFileSync} from 'node:fs';
import {PNG} from 'pngjs';
import puppeteer from 'puppeteer-core';
import lighthouse from 'lighthouse';

const input = JSON.parse(readFileSync(0, 'utf8'));
const deny = createServer(socket=>socket.destroy());
await new Promise((resolve,reject)=>deny.once('error',reject).listen(0,'127.0.0.1',resolve));
const origin = new URL(input.url).origin;
const csp = "default-src 'none'; script-src 'none'; object-src 'none'; style-src 'unsafe-inline' 'self'; img-src 'self' data:; font-src 'self' data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; frame-ancestors 'none'; worker-src 'none'";
let browser;
try {
  browser = await puppeteer.launch({
    executablePath:process.argv[2], headless:true, pipe:true, timeout:25000,
    args:['--disable-background-networking','--disable-sync','--disable-extensions','--disable-quic',
      '--disable-component-update','--no-first-run','--disable-default-apps','--disable-breakpad',
      '--host-resolver-rules=MAP * ~NOTFOUND','--proxy-bypass-list=<-loopback>',
      '--proxy-server=http://127.0.0.1:'+deny.address().port,
      '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'],
  });
  const page = await browser.newPage();
  await page.setBypassServiceWorker(true);
  await page.setRequestInterception(true);
  page.on('request', req=>{
    if(req.isInterceptResolutionHandled())return;
    const url = new URL(req.url());
    const block=()=>req.abort('blockedbyclient').catch(()=>{});
    if(url.origin!==origin || url.search || req.method()!=='GET')return block();
    const main=req.isNavigationRequest() && req.url()===input.url && req.frame()===page.mainFrame();
    const hit=Object.hasOwn(input.assets,url.pathname) && input.assets[url.pathname];
    if(!main && (!hit || !['image','stylesheet','font'].includes(req.resourceType())))return block();
    req.respond({status:200,headers:{'Content-Security-Policy':csp,'X-Content-Type-Options':'nosniff',
      'X-DNS-Prefetch-Control':'off','Cache-Control':'no-store'},
      contentType:main?'text/html; charset=utf-8':hit[0],
      body:main?input.html:Buffer.from(hit[1],'base64')}).catch(()=>{});
  });
  const flags={onlyCategories:['performance','accessibility','seo'],logLevel:'silent',
    output:'json',maxWaitForLoad:20000,disableStorageReset:true};
  const {lhr}=await lighthouse(input.url,flags,undefined,page);
  if(lhr.runtimeError || lhr.finalDisplayedUrl!==input.url || lhr.categories.performance.score==null)throw Error('incomplete navigation');
  const score=k=>lhr.categories[k].score==null?null:Math.round(100*lhr.categories[k].score);
  const val=k=>lhr.audits[k]?.numericValue??null;
  const violations=lhr.categories.accessibility.auditRefs.filter(a=>lhr.audits[a.id]?.score===0).map(a=>a.id);
  const metrics={version:lhr.lighthouseVersion,performance:score('performance'),seo:score('seo'),
    accessibility:score('accessibility'),lcp:Math.round(val('largest-contentful-paint')||0),
    cls:val('cumulative-layout-shift'),tbt:val('total-blocking-time'),violations:violations.slice(0,16)};
  await page.setViewport({width:1200,height:768,deviceScaleFactor:1});
  await page.goto(input.url,{waitUntil:'load',timeout:13000});
  await page.evaluate(async()=>{
    const style=document.createElement('style');
    style.textContent='*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
    document.head.append(style);
    await document.fonts.ready;
  });
  const png = Buffer.from(await page.screenshot({type:'png',captureBeyondViewport:false}));
  if(png.length>3200000 || page.url()!==input.url)throw Error('invalid capture');
  let change=null;
  if(input.baseline){
    const old=PNG.sync.read(Buffer.from(input.baseline,'base64'));
    const current=PNG.sync.read(png);
    if(old.width!==current.width||old.height!==current.height)throw Error('different dimensions');
    let count=0;
    for(let i=0;i<old.data.length;i+=4){
      if(Math.max(...[0,1,2].map(k=>Math.abs(old.data[i+k]-current.data[i+k])))>32) count++;
    }
    change=Math.round(10000*count/(current.width*current.height))/100;
  }
  process.stdout.write(JSON.stringify({metrics,change,png:png.toString('base64')}));
} finally {
  await browser?.close();
  deny.close();
}
