export const guides = {
  cache: {
    title: "Eficiência do cache", icon: "▤", subtitle: "Origin, sem cache, MISS e HIT",
    objective: "Compare o custo de buscar um objeto na origem com o de entregá-lo de um cache já aquecido.",
    question: "Leia o tempo total, o estado do cache e as consultas observadas no Origin. Use a mesma mídia nas quatro condições.",
    treatments: {A:"A · Origin direto", B:"B · Edge sem cache", C:"C · Cache inicialmente frio", D:"D · Cache aquecido"},
    defaults: {treatment:"A", clients:1, duration:20, objects:3},
  },
  latency: {
    title: "Latência e distância", icon: "◉", subtitle: "Compare acesso livre e atraso adicional",
    objective: "Observe como o atraso adicional no acesso afeta a chegada do primeiro byte.",
    question: "O atraso é um tratamento local por sentido. O ensaio permite estudar seu efeito, sem representar uma distância geográfica exata.",
    treatments: {free:"Baseline livre", delay:"Atraso em ambos os sentidos"},
    defaults: {treatment:"free", delay:25, clients:1, duration:20, objects:3, linkScope:"access", cacheCase:"C"}, network:true,
  },
  bandwidth: {
    title: "Banda e congestionamento", icon: "◔", subtitle: "Compartilhe um enlace de entrega",
    objective: "Observe a vazão quando clientes compartilham a mesma fila de saída do Edge.",
    question: "Compare vazão agregada e tempo total. A banda configurada pertence ao enlace inteiro.",
    treatments: {free:"Sem limitação artificial", rate:"Banda limitada"},
    defaults: {treatment:"free", rate:5, clients:3, duration:20, objects:3}, network:true, warm:true,
  },
  impairments: {
    title: "Jitter e perda", icon: "∿", subtitle: "Isole um fator por rodada",
    objective: "Compare atraso constante, variação de atraso e perda, alterando um fator por vez.",
    question: "Use o mesmo atraso base ao comparar jitter. Drops de pacotes e falhas HTTP são medidas diferentes.",
    treatments: {constant:"Atraso constante", jitter:"Atraso com jitter", loss:"Atraso com perda"},
    defaults: {treatment:"constant", delay:25, jitter:10, loss:1, clients:1, duration:20, objects:3}, network:true,
  },
  abr: {
    title: "Streaming adaptativo", icon: "▶", subtitle: "Compare ABR e qualidade fixa no player",
    objective: "Reproduza a mesma publicação em qualidade automática e fixa sob o mesmo limite de banda.",
    question: "Playlists e recorte de todas as variantes serão aquecidos. Compare a representação apresentada, o buffer e as interrupções.",
    treatments: {auto:"Qualidade automática (ABR)", fixed:"Qualidade fixa"},
    defaults: {treatment:"auto", rate:2, duration:40, playSeconds:16, networkCase:"stable"}, network:true,
  },
  routing: {
    title: "Balanceamento", icon: "⇄", subtitle: "Distribua consumidores entre os Edges",
    objective: "Observe onde o Controller coloca os clientes automáticos enquanto parte da carga usa o Edge 01.",
    question: "Examine clientes observados e requisições por Edge. Repita com outra política usando os mesmos parâmetros.",
    treatments: {"round-robin":"Round Robin", "least-load":"Menor carga", "least-latency":"Menor latência",
      adaptive:"Adaptativa", random:"Aleatória"},
    defaults: {treatment:"round-robin", clients:4, directed:1, duration:20, objects:3, routingDelay:0, delay:40}, warm:true,
  },
  availability: {
    title: "Disponibilidade e failover", icon: "◇", subtitle: "Observe saúde e decisões do Controller",
    objective: "Observe separadamente a saúde do Nginx, a sonda de entrega e as decisões de rota.",
    question: "A indisponibilidade real pode provocar reatribuição de uma sessão automática. O Runner ainda não agenda nem confirma uma falha focal em um cenário guiado.",
    observeOnly:true,
  },
};

export function unavailable(id, platform, assets, prepareOnly = false) {
  const lesson = guides[id];
  if (lesson.observeOnly) return null;
  if (!platform?.online) return "Aguardando o Runner local.";
  if (lesson.network && !prepareOnly && !(platform.netem?.available && platform.netem?.baseline_verified)) return "O host ainda não confirmou suporte ao NetEm.";
  if (!assets.length) return id === "abr" ? "O catálogo precisa de uma publicação adaptativa." : "Aguardando o catálogo.";
  return null;
}

export function profileFor(id, values) {
  const {treatment, edge, delay, jitter, loss, rate, duration} = values;
  if (treatment === "free" || id === "cache" || id === "abr" && values.networkCase !== "limited" ||
      id === "routing" && !Number(values.routingDelay)) return [];
  const link = id === "routing" ? "client-edge-0" + values.routingDelay :
    id === "latency" && values.linkScope === "upstream" ? edge + "-origin" : "client-" + edge;
  return [{
    schema_version:1, link, direction:["bandwidth", "abr"].includes(id) ? "reverse" : "both",
    delay_ms:["latency", "impairments", "routing"].includes(id) ? delay : 0,
    jitter_ms:treatment === "jitter" ? jitter : 0,
    distribution:treatment === "jitter" && jitter > 0 ? "normal" : "uniform",
    loss_pct:treatment === "loss" ? loss : 0,
    rate_mbps:["bandwidth", "abr"].includes(id) ? rate : null,
    queue_packets:1000, duration_s:duration, offset_s:0, seed:null,
  }];
}

export function guidePlan(id, environment, values) {
  const {treatment, edge, asset, clients, directed, duration, objects, concurrency, rps, mib = 16} = values;
  const browser = id === "abr";
  const condition = id === "cache" ? treatment : id === "routing" ? "R" :
    id === "latency" ? values.cacheCase ?? "C" : ["bandwidth","abr"].includes(id) ? "D" : "C";
  let groups = [];
  if (!browser) {
    const group = {id:"demonstracao", clients, destination:condition === "A" ? "origin" : edge,
      assets:[asset], workload:"paced", arrival:"simultaneous", duration_s:duration, max_requests:objects};
    groups = id === "routing" ? [
      {...group, id:"dirigidos", clients:directed, destination:"edge-01"},
      {...group, id:"automaticos", clients:clients-directed, destination:"automatic", policy:treatment},
    ] : [group];
  }
  const browserPlan = browser && asset ? {media_id:asset.media_id, version:asset.version, edge,
    quality:treatment === "auto" ? "auto" : asset.profile, play_seconds:values.playSeconds} : null;
  const label = browser ? treatment + "-" + values.networkCase : treatment.toLowerCase();
  return {schema_version:2, environment, condition, mode:browser || values.guideMode === "exploratory" && ["A","B","C"].includes(condition) ? "exploratory" : "scientific", browser,
    ...(browserPlan ? {browser_plan:browserPlan} : {}), repetitions:1, network_plan:profileFor(id, values),
    load:{schema_version:1, name:`guia-${id}-${label}`, seed:46, retries:0,
      ...(environment === "wan" ? {timeout_s:10} : {}),
      global_limits:{clients:browser ? 1 : environment === "local" && values.guideMode === "exploratory" &&
        ["A","B","C"].includes(condition) ? Math.max(clients, values.clientLimit ?? clients) : clients, connections:browser ? 1 : concurrency, rps:browser ? 1 : rps,
        mib, duration_s:duration}, groups}};
}
