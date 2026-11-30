import {deepEqual, equal, ok} from "node:assert/strict";
import {test} from "node:test";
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
