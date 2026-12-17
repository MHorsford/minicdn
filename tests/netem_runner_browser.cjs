const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, responses} = require("./experiment-browser.cjs");
const route = process.argv[2];
const interfaceOnly = process.argv[3] === "interface";

async function main() {
  await attach();
  await send("Network.setBlockedURLs", {urls:["https://*"]});
  await until(async () => {
    try {
      return await evaluate('document.querySelector("#asset")?.options.length>=2 && !document.querySelector("#start").disabled');
    } catch (error) {
      if (/context.*destroyed|Cannot find context/i.test(error.message)) return null;
      throw error;
    }
  },18000);
  if (!interfaceOnly) {
    const via = await until(() => evaluate(`(async()=>{
      const control = (await import("/static/controller.mjs")).control;
      const state = await control("/api/lab");
      if (state.active?.id !== ${JSON.stringify(route)} || state.active.state!=="running") return null;
      return state.active;
    })()`),65000);
    assert.equal(via.id,route);
    assert.equal(via.state,"running");
    assert.equal(via.browser_allowed,true);
    await evaluate(`(() => {
      const byId=id=>document.getElementById(id);
      byId("asset").selectedIndex=1;
      byId("asset").dispatchEvent(new Event("change"));
      byId("source").value="edge-01";
      byId("source").dispatchEvent(new Event("change"));
      const previous=URL.createObjectURL;
      URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.exportedNetem=blob;return previous(blob)};
      byId("start").click();
      return true;
    })()`);
    await until(() => evaluate('document.querySelector("video").currentTime>.5'),20000);
    const snapshots=[];
    const started=Date.now();
    while (Date.now()-started<64000) {
      snapshots.push(await evaluate(`({
        t:new Date().toISOString(), position:document.querySelector("video").currentTime,
        mode:document.querySelector("#playback-mode-status").textContent,
        link:document.querySelector("#stream-network").textContent,
        bitrate:document.querySelector("#bitrate").textContent,
        buffer:document.querySelector("#buffer").textContent,
        abr:document.querySelector("#abr-estimate").textContent
      })`));
      await new Promise(resolve=>setTimeout(resolve,1500));
    }
    const session=await evaluate(`(() => {
      document.querySelector("#stop").click();
      document.querySelector("#export").click();
      return globalThis.exportedNetem.text().then(JSON.parse);
    })()`);
    const network=responses.filter(row=>row.url.includes("/videos/")).map(row=>({
      url:row.url,status:row.status,cache:row.fromDiskCache,
      headers:Object.fromEntries(Object.entries(row.headers).map(([k,v])=>[k.toLowerCase(),v])
        .filter(([k])=>/^(x-(request-id|cache-status|edge-id|minicdn-browser-cache)|access-control-allow-origin)$/.test(k)))
    }));
    console.log(JSON.stringify({type:"playback",session,snapshots,network}));
    assert.equal(session.experiment_id,route);
    assert.equal(session.browser_cache_mode,"experimental");
    assert(session.experiment_network_epoch);
    assert(network.some(row=>row.url.endsWith(".ts") && row.status===200));
    assert(network.every(row=>new URL(row.url).host==="127.0.0.1:47181" && row.headers["x-cache-status"]!=="BYPASS"));
    assert(snapshots.some(row=>row.link.includes("1 Mb/s")));
    assert(snapshots.some(row=>row.link.includes("2 Mb/s")));
  }
  await until(() => evaluate(`fetch("/api/lab/runs/${route}",{headers:{"X-MiniCDN-Control":"1"}})
    .then(r=>r.json()).then(row=>row.state==="completed")`), 40000);
  await evaluate('location.hash="#resultados"; true');
  await until(() => evaluate(`Array.from(document.querySelector("#results-run").options).some(o=>o.value===${JSON.stringify(route)})`), 12000);
  await evaluate(`(() => {
    const result=document.querySelector("#results-run");
    result.value=${JSON.stringify(route)};
    result.dispatchEvent(new Event("change"));
    return true;
  })()`);
  await until(() => evaluate('Array.from(document.querySelectorAll("#results-charts figcaption"), e=>e.textContent).some(s=>s.startsWith("Buffer real"))'), 12000);
  const charts = await evaluate('Array.from(document.querySelectorAll("#results-charts figcaption"), e=>e.textContent)');
  assert(charts.some(title=>title.startsWith("Limite agregado confirmado")));
  assert(charts.some(title=>title.startsWith("Buffer real")));
  await evaluate(`(async () => {
    location.hash="#laboratorio";
    const run=await fetch("/api/lab/runs/${route}/files/run/scenario.json",{headers:{"X-MiniCDN-Control":"1"}})
      .then(r=>r.json());
    run.network_plan=[];
    run.load.global_limits.duration_s=40;
    run.browser=false;
    globalThis.importLabScenario=object=>{
      const input=document.querySelector("#lab-import");
      const transfer=new DataTransfer();
      transfer.items.add(new File([JSON.stringify(object)],"cenário.json",{type:"application/json"}));
      input.files=transfer.files;
      input.dispatchEvent(new Event("change"));
    };
    const create=URL.createObjectURL;
    URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.exportedNetem=blob;return create(blob)};
    globalThis.importLabScenario(run);
    return true;
  })()`);
  await until(() => evaluate('document.querySelector("#lab-status").textContent.includes("Cenário importado")'),10000);
  await until(() => evaluate('!document.querySelector("#network-editor").disabled'), 5000);
  await evaluate(`(() => {
    const preset=document.querySelector("#network-preset");
    preset.value="rate"; preset.dispatchEvent(new Event("change"));
    document.querySelector("#network-add").click();return true;
  })()`);
  try {
    await until(() => evaluate('document.querySelector("#network-plan").textContent.includes("2 Mb/s")'),10000);
  } catch (error) {
    console.error(await evaluate('document.querySelector("#lab-status").textContent'));
    throw error;
  }
  const exported = await evaluate(`(() => {
    globalThis.exportedNetem=null;
    document.querySelector("#lab-export").click();
    return true;
  })()`);
  assert(exported);
  await until(() => evaluate('Boolean(globalThis.exportedNetem)'),7000);
  const draft = await evaluate('globalThis.exportedNetem.text().then(JSON.parse)');
  assert.equal(draft.schema_version,2);
  assert.equal(draft.network_plan[0].rate_mbps,2);
  assert.equal(draft.network_plan[0].direction,"reverse");
  await evaluate(`(() => {globalThis.importLabScenario(${JSON.stringify(draft)});return true;})()`);
  await until(() => evaluate('document.querySelector("#lab-status").textContent.includes("Cenário importado")'),7000);
  console.log(JSON.stringify({type:"interface",charts,draft,imported:true}));
  await evaluate(`(() => {
    document.querySelector("#lab-mode").value="exploratory";
    document.querySelector("#lab-duration").value=40;
    document.querySelector("#lab-start").click();
    return true;
  })()`);
  const active = await until(() => evaluate(`(async () => {
    const h={"X-MiniCDN-Control":"1"};
    const p=await fetch("/api/lab",{headers:h}).then(r=>r.json());
    if(p.active?.state!=="running") return null;
    const s=await fetch("/api/lab/runs/"+p.active.id,{headers:h}).then(r=>r.json());
    return s.network?.state==="verified" && !document.querySelector("#lab-cancel").disabled ? s : null;
  })()`),55000);
  await evaluate('document.querySelector("#lab-cancel").click(); true');
  const done = await until(() => evaluate(`fetch("/api/lab/runs/${active.id}",{headers:{"X-MiniCDN-Control":"1"}})
    .then(r=>r.json()).then(s=>s.state==="cancelled"?s:null)`),32000);
  assert(done.network_restored && done.cache_restored);
  console.log(JSON.stringify({type:"ui-cancel",id:done.id,state:done.state,
    network_restored:done.network_restored,cache_restored:done.cache_restored}));
}
run(main,232000);
