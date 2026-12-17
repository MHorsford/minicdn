
import assert from "node:assert/strict";
import {test} from "node:test";
import {interventionMarkers, lineChart} from "../portal/static/charts.mjs";
import {continuousBuffer, deliveryTotals, Session} from "../portal/static/session.mjs";
import {getCatalog, mediaPath, validateTarget} from "../portal/static/network.mjs";
import {catalogDuration, filterPublications} from "../portal/static/catalog.mjs";
import {bufferedSpans, playerTime} from "../portal/static/player.mjs";

const base = "http://127.0.0.1:8080";
const id = n => n.toString(16).padStart(32, "0");
const version = id(42);
const media = n => ({
  id:id(n), title:"Sintético", stream_type:"fixed",
  manifest_path:"/videos/" + id(n) + "/" + version + "/index.m3u8",
  qualities:[{profile:"360p"}],
});

test("destinos ficam limitados à versão e à fonte escolhidas", () => {
  const {manifest_path} = media(1);
  const asset = mediaPath(manifest_path);
  assert.equal(validateTarget(base + manifest_path, base, asset).pathname, manifest_path);
  for (const illegal of [
    base + manifest_path + "?skip",
    base + manifest_path.replace("/index", "/%69ndex"),
    base + manifest_path.replace(version, id(43)),
    "http://127.0.0.1:8081" + manifest_path,
    base + manifest_path.replace("index.m3u8", "staging/index.m3u8"),
  ]) assert.throws(() => validateTarget(illegal, base, asset));
});

test("catálogo aceita paginação e rejeita cursor repetido", async () => {
  const request = [];
  const list = await getCatalog(base, async url => {
    request.push(url.searchParams.get("after"));
    return Response.json(url.searchParams.has("after") ?
      {items:[media(2)],next_after:null} : {items:[media(1)],next_after:id(1)});
  });
  assert.deepEqual(request,[null,id(1)]);
  assert.equal(list.length,2);
  await assert.rejects(getCatalog(base, async () => Response.json(
    {items:[media(1)],next_after:id(1)})), /inválido/);
});

test("a pesquisa local usa títulos sem distinguir acentos ou maiúsculas", () => {
  const publications = [{...media(1), title:"Análise de vídeo"}, {...media(2), title:"Controle"}];
  assert.deepEqual(filterPublications(publications, "  VIDEO "), [publications[0]]);
  assert.deepEqual(filterPublications(publications, "   "), publications);
  assert.deepEqual(filterPublications(publications, "sem resultado"), []);
});

test("duração ausente fica vazia e minutos e horas mantêm o formato", () => {
  for (const value of [null, undefined, 0, -1, Infinity, "30"]) assert.equal(catalogDuration(value), "");
  assert.equal(catalogDuration(0.2), "0:01");
  assert.equal(catalogDuration(83.5), "1:24");
  assert.equal(catalogDuration(3724), "1:02:04");
});

test("o relógio do player apresenta zero, horas e ausência de duração", () => {
  for (const value of [null, -1, NaN, Infinity]) assert.equal(playerTime(value), "—");
  assert.equal(playerTime(0), "0:00");
  assert.equal(playerTime(59.9), "0:59");
  assert.equal(playerTime(3724), "1:02:04");
});

test("a barra exibe intervalos reais de buffer, preserva lacunas e corta no fim", () => {
  const ranges = {length:3,start:i=>[0,50,110][i],end:i=>[25,125,140][i]};
  assert.deepEqual(bufferedSpans(ranges, 100), [[0,25],[50,50]]);
  assert.deepEqual(bufferedSpans(ranges, Infinity), []);
  assert.deepEqual(bufferedSpans({length:0}, 100), []);
});

test("buffer usa somente o intervalo contínuo", () => {
  const ranges = {length:2,start:i=>[0,4][i],end:i=>[2,9][i]};
  assert.equal(continuousBuffer(ranges,1.5),.5);
  assert.equal(continuousBuffer(ranges,3),0);
});

test("startup, stall confirmado, pause/seek e bitrate ponderado", () => {
  const s = new Session({quality:"auto"}, 1000);
  const sample = (now, position, buffer=.1, paused=false, seeking=false) =>
    s.sample({now,position,buffer,paused,seeking,rate:1});
  s.wait(1040);
  assert.equal(s.summary(1050).stall_count,null);
  s.playing(1100);
  s.frame(1110,{profile:"360p",bitrate:800000},640,360);
  sample(1120,0,2);
  sample(1320,.2,1.8);
  s.wait(1400);
  sample(1440,.2);
  sample(1750,.2);
  assert.equal(s.summary(1760).stall_count,1);
  sample(1800,.3,2);
  s.suspend("paused",1820);
  sample(2600,.3,0,true);
  s.suspend("seeking",2800);
  sample(3000,2,0,false,true);
  s.playing(3100);
  s.frame(3120,{profile:"480p",bitrate:1400000},854,480);
  sample(3120,2,3);
  sample(3320,2.2,2.8);
  s.end("ended",3350);
  const summary = s.summary(3350);
  assert.equal(summary.startup_ms,100);
  assert.equal(summary.stall_seconds,.4);
  assert.equal(summary.stall_count,1);
  assert.equal(summary.quality_switches,1);
  assert.ok(Math.abs(summary.avg_played_bitrate_bps - 1040000) < 0.01);
  assert.ok(Math.abs(summary.rebuffering_ratio_percent - 100 * .4/.9) < 0.01);
  assert.equal(s.export().incomplete,false);
});

test("autoplay bloqueado não vira startup zero ou interrupção", () => {
  const session = new Session({quality:"fixed"}, 100);
  session.wait(300);
  session.end("autoplay-blocked", 450);
  const {summary, incomplete} = session.export();
  assert.equal(incomplete,true);
  assert.equal(summary.startup_ms,null);
  assert.equal(summary.rebuffering_ratio_percent,null);
  assert.equal(summary.stall_count,null);
});

test("progresso anterior ao sinal de espera não encerra stall", () => {
  const s = new Session({quality:"fixed"}, 100);
  s.playing(150);
  const sample = (now, position) => s.sample({now,position,buffer:.04,paused:false,seeking:false,rate:1});
  sample(180,.1);
  s.wait(220,.15);
  sample(260,.15);
  sample(560,.15);
  assert.equal(s.summary(560).stall_count,1);
  s.suspend("paused",600);
  assert.equal(s.summary(1100).stall_seconds,.38);
});


test("acumulados contam apenas HIT e MISS comprovados na rede", () => {
  const rows = [
    {transport:"network", status:200, cache_status:"HIT", bytes:60},
    {transport:"network", status:200, cache_status:"MISS", bytes:40},
    {transport:"browser-cache", status:200, cache_status_header:"HIT", bytes:500},
    {transport:"unconfirmed", status:200, cache_status_header:"HIT", bytes:800},
    {transport:"network", status:503, error:"HTTP 503", cache_status:"MISS", bytes:null},
  ];
  const result = deliveryTotals(rows);
  assert.equal(result.eligible, 2);
  assert.equal(result.hits, 1);
  assert.equal(result.misses, 1);
  assert.equal(result.request_hit_percent, 50);
  assert.equal(result.byte_hit_percent, 60);
  assert.equal(result.stages["browser-cache"].bytes, 500);
  assert.equal(deliveryTotals([]).request_hit_percent, null);
});

test("erro de esgotamento HLS confirma espera mesmo com 0,21 s de buffer", () => {
  const session = new Session({quality:"720p"}, 0);
  session.playing(20);
  session.sample({now:100, position:1.8, buffer:.22, paused:false, seeking:false, rate:1});
  session.wait(120, 1.8);
  session.wait(135, 1.8, {corroborated:true});
  session.sample({now:550, position:1.8, buffer:.21, paused:false, seeking:false, rate:1});
  session.playing(900);
  session.sample({now:1050, position:1.92, buffer:1.8, paused:false, seeking:false, rate:1});
  assert.equal(session.summary(1050).stall_count, 1);
  assert.ok(session.summary(1050).stall_seconds > .7);
  session.suspend("seeking", 1100);
  session.wait(1120, 1.92, {corroborated:true});
  session.sample({now:1600, position:1.92, buffer:0, paused:false, seeking:true, rate:1});
  assert.equal(session.summary(1600).stall_count, 1);
});


test("eventos externos usam o instante da origem e preservam a sessão que os recebeu", () => {
  const session = new Session({run_id:"browser-run", session_id:"browser-session"}, 1000);
  const eventUtc = new Date(performance.timeOrigin + 3250).toISOString();
  const event = {id:"generator:1", type:"client_enter", utc:eventUtc, run_id:"generator",
    session_id:"virtual", client_id:"cliente-1", edge_id:"edge-02", policy:"round-robin", offset_ms:7};
  assert.equal(session.peerEvent({...event, utc:"inválido"}), false);
  assert.equal(session.peerEvent(event), true);
  assert.equal(session.peerEvent(event), false);
  const result = session.export().events.at(-1);
  assert.equal(result.session_id, "browser-session");
  assert.equal(result.actor_session_id, "virtual");
  assert.equal(result.actor_run_id, "generator");
  assert.equal(result.utc, eventUtc);
  assert.ok(Math.abs(result.offset_ms-2250) < 1);
  assert.equal(result.policy, "round-robin");
  assert.match(interventionMarkers([result], r => r.offset_ms/1000)[0][1], /Entrada.*edge-02/u);
  session.end("stopped", 3500);
  assert.equal(session.peerEvent({...event, id:"generator:2"}), false);
});

test("a série existente usa o eixo comum e exibe só intervenções dentro da janela", () => {
  const make = (tag) => ({tag, children:[], attributes:{},
    append(...children) { this.children.push(...children); },
    setAttribute(key,value) { this.attributes[key] = String(value); }});
  globalThis.document = {createElement:make, createElementNS: (_ns, tag) => make(tag)};
  try {
    const chart = lineChart("Buffer", [[4,2],[6,3]], "s", "s", {
      markers:[[2,"Rede aplicada"], [9,"Rede restaurada"], [14,"Fora da janela"]], domain:[0,10],
    });
    const lines = chart.children.find(el => el.tag === "svg").children.filter(el => el.tag === "line");
    assert.equal(lines.length, 2);
    assert.equal(Number(lines[0].attributes.x1), 52.8);
    assert.equal(lines[0].children[0].textContent, "2.00 s · Rede aplicada");
    assert.match(lines[1].children[0].textContent, /Rede restaurada/u);
  } finally {
    delete globalThis.document;
  }
});
