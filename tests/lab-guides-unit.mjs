import {deepEqual, equal, ok} from "node:assert/strict";
import {test} from "node:test";
import {warmEstimate} from "../portal/static/lab-live.mjs";
import {guidePlan, guides, unavailable} from "../portal/static/lab-guides.mjs";

const asset = {media_id:"a".repeat(32), version:"b".repeat(32), profile:"720p"};
const together = {asset, edge:"edge-01", concurrency:2, rps:5};

test("cache guides preserve the demand parameters across the four conditions", () => {
  const inputs = {...guides.cache.defaults, ...together};
  const series = Object.keys(guides.cache.treatments).map(treatment =>
    guidePlan("cache","local",{...inputs,treatment}));
  deepEqual(series.map(row=>row.condition), ["A","B","C","D"]);
  deepEqual(series.map(row=>row.load.groups[0].destination), ["origin","edge-01","edge-01","edge-01"]);
  equal(new Set(series.map(row=>JSON.stringify(row.load.groups[0].assets))).size,1);
  ok(series.every(row=>!row.browser && !row.network_plan.length && row.load.seed===46));
  ok(series.every(row=>/^[a-z0-9][a-z0-9-]{0,39}$/.test(row.load.name)));
  equal(guidePlan("cache","local",{...inputs,mib:24}).load.global_limits.mib,24);
});

test("routing separates directed clients and real ABR uses a browser-only plan", () => {
  const routing=guidePlan("routing","local",{...guides.routing.defaults,...together});
  deepEqual(routing.load.groups.map(g=>[g.clients,g.destination]),[[1,"edge-01"],[3,"automatic"]]);
  const abr=guidePlan("abr","local",{...guides.abr.defaults,...together,networkCase:"limited"});
  equal(abr.mode,"exploratory");
  ok(abr.browser && abr.load.groups.length===0);
  equal(abr.network_plan[0].direction,"reverse");
  equal(abr.browser_plan.quality,"auto");
  const wan = {environment:"wan",online:true,netem:{available:true,baseline_verified:true}};
  equal(unavailable("abr",wan,[asset]),null);
  ok(unavailable("abr",wan,[]));
  const stable = guidePlan("abr","wan",{...guides.abr.defaults,...together,treatment:"fixed"});
  equal(stable.browser_plan.quality,"720p");
  equal(stable.network_plan.length,0);
  equal(guidePlan("routing","wan",{...guides.routing.defaults,...together,routingDelay:2,treatment:"adaptive"})
    .network_plan[0].link,"client-edge-02");
  equal(unavailable("availability",{environment:"wan",online:true},[]),null);
});

test("Network condition changes preserve one-factor contrasts", () => {
  const band = guidePlan("bandwidth","wan",{...guides.bandwidth.defaults,...together,treatment:"rate"});
  equal(band.condition,"D");
  equal(band.network_plan[0].rate_mbps,5);
  const jitter=guidePlan("impairments","local",{...guides.impairments.defaults,...together,treatment:"jitter"});
  const loss=guidePlan("impairments","local",{...guides.impairments.defaults,...together,treatment:"loss"});
  equal(jitter.network_plan[0].loss_pct,0);
  equal(loss.network_plan[0].jitter_ms,0);
  equal(jitter.network_plan[0].delay_ms,loss.network_plan[0].delay_ms);
});

test("exploratory cold runs can reserve more local consumers without changing warm protocols", () => {
  const base = {...guides.cache.defaults, ...together, guideMode:"exploratory", clientLimit:4};
  const cold = guidePlan("cache", "local", {...base, treatment:"C"});
  equal(cold.mode, "exploratory");
  equal(cold.load.global_limits.clients, 4);
  equal(cold.load.groups[0].clients, 1);
  equal(guidePlan("cache", "wan", {...base, treatment:"C"}).load.global_limits.clients, 1);
  equal(guidePlan("cache", "local", {...base, treatment:"D"}).mode, "scientific");
});

test("ABR estimates the variants, playlists and WAN spacing using published metadata", () => {
  const media = {duration_seconds:60, segment_seconds:2, qualities:[
    {profile:"360p", segment_count:30, average_bandwidth_bps:500000},
    {profile:"720p", segment_count:30, average_bandwidth_bps:2000000},
  ]};
  const budget = {warm_margin_s:12, warm_bytes_cap:32*1048576, warm_seconds_cap:120};
  const wan = {open:true, attempts:42, attempt_limit:48, bytes:0, byte_limit:120*1048576,
    interval_s:2, margin_bytes:65536, deadline:Date.now()/1000+100};
  const estimate = warmEstimate(media, 8, budget, wan);
  equal(estimate.objects, 23);
  equal(estimate.floor, 44);
  equal(estimate.bytes, 6250000);
  ok(estimate.blockers.some(row => row.includes("tentativas")));
  equal(warmEstimate(media, 8, budget, null).blockers.length, 0);
});
