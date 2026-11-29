/* Retém um GET futuro com CDP, depois o projeto de teste para o Edge realmente atribuído. */
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, responses, pausedRequests} = require("./experiment-browser.cjs");

async function test() {
  const syncDir = process.argv[2];
  await attach();
  await until(() => evaluate('document.getElementById("start") && !document.getElementById("start").disabled'));
  await until(() => evaluate(`fetch("/api/edges",{headers:{"X-MiniCDN-Control":"1"}}).then(r=>r.json())
    .then(data=>data.edges.every(row=>row.delivery.state==="up"))`));
  const reservation = await evaluate(`fetch("/api/sessions",{method:"POST",
    headers:{"X-MiniCDN-Control":"1","Content-Type":"application/json"},
    body:JSON.stringify({run_id:"browser-failure-test",media_id:"${"0".repeat(31)}1",version:"${"0".repeat(30)}44",
      profile:"fixed",policy:"manual",target:"edge-02"})})
      .then(async response=>{const data=await response.json();return {...data,status:response.status};})`);
  assert.equal(reservation.status,201);
  await send("Fetch.enable", {patterns:[{urlPattern:"http://127.0.0.1:47181/videos/*/segment00003.ts",requestStage:"Request"}]});
  await evaluate(`document.querySelector("#source").value="automatic";
    document.querySelector("#source").dispatchEvent(new Event("change"));
    document.querySelector("#policy").value="least-load";
    document.querySelector("#start").click(); true`);
  const initial = await until(() => evaluate(`(() => {
    const v=document.querySelector("video"), route=document.querySelector("#route-detail").textContent;
    return v.currentTime>.5 && route.includes("Edge 01") ? {position_s:v.currentTime,route} : null;
  })()`),13000);
  const held = await until(() => pausedRequests[0],13000);
  const beforeStop = await evaluate('document.querySelector("video").currentTime');
  fs.writeFileSync(path.join(syncDir,"trigger.json"),JSON.stringify({...initial,before_stop_position_s:beforeStop}));
  await until(() => fs.existsSync(path.join(syncDir,"edge-stopped")),22000);
  const releaseAt = Date.now();
  await send("Fetch.failRequest",{requestId:held.requestId,errorReason:"ConnectionRefused"});
  await send("Fetch.disable");
  let resumed = false, verifiedAt = null;
  try {
    await until(() => evaluate(`(() => {
      const v=document.querySelector("video"), route=document.querySelector("#route-detail").textContent;
      return route.includes("Edge 02") && !v.paused && v.readyState>=2 && v.currentTime>6.05 &&
        document.querySelector("#player-status").textContent==="Reproduzindo." ? v.currentTime : null;
    })()`),52000);
    resumed = true;
    verifiedAt = Date.now();
  } catch (error) {
    if (error.message !== "Prazo do teste no navegador esgotado.") throw error;
  }
  const last = await evaluate(`(() => {
    const video=document.querySelector("video");
    return {position_s:video.currentTime, paused:video.paused, ready_state:video.readyState,
      route:document.querySelector("#route-detail").textContent,
      status:document.querySelector("#player-status").textContent};
  })()`);
  const dashboard = await evaluate(`fetch("/api/edges",{headers:{"X-MiniCDN-Control":"1"}}).then(r=>r.json())
    .then(data=>({edges:data.edges.map(({edge_id,process,delivery})=>({edge_id,process,delivery})),
      reassignments:data.decisions.filter(row=>row.previous_edge)}))`);
  await evaluate(`(() => {const keep=URL.createObjectURL;
    URL.createObjectURL=b=>{if(b instanceof Blob && b.type==="application/json") globalThis.measure=b;return keep(b)};
    document.querySelector("#export").click();return true;})()`);
  const data = await until(()=>evaluate('globalThis.measure ? globalThis.measure.text().then(JSON.parse) : null'));
  const failure = data.events.find(event=>event.type==="route_failure");
  const reassignment = data.events.find(event=>event.type==="route_reassigned");
  const restart = data.events.find(event=>event.type==="route_resumed");
  await evaluate(`document.querySelector("#stop").click();
    fetch("/api/sessions/${reservation.session_id}",{method:"DELETE",headers:{"X-MiniCDN-Control":"1"}});true`);
  console.log(JSON.stringify({initial,before_stop_position_s:beforeStop,last,resumed,release_to_verified_ms:verifiedAt == null ? null : verifiedAt - releaseAt,held:new URL(held.request.url).pathname,
    failure,reassignment,restart,session_id:data.session_id, summary:data.summary, requests:data.requests,
    events:data.events,dashboard,response_count:responses.length},null,2));
  assert(resumed && failure && reassignment && restart, "Retomada não confirmada no prazo; observações preservadas.");
  assert.equal(failure.source_id,"edge-01");
  assert.equal(reassignment.source_id,"edge-02");
  assert(data.requests.some(row=>row.edge_id==="edge-02" && row.status===200 && row.kind==="segment"));
}

run(test,120000);
