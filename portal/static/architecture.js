"use strict";
(() => {
  const root = document.querySelector("[data-architecture]");
  if (!root) return;
  const {nodes, chapters, trees, policies, profiles} = window.miniCdnArchitecture;
  const ns = "http://www.w3.org/2000/svg";
  const palette = {
    infra:"#76bef8", media:"#68d9a7", control:"#c6afff",
    network:"#ffc07c", failure:"#ff9399", muted:"#9eafbe",
  };
  const colors = {request:palette.infra,response:palette.media,control:palette.control,dependency:palette.muted,failure:palette.failure,local:palette.muted};
  const icon = {
    infra:"M2 3h16v6H2z M2 12h16v6H2z M5 6h2 M5 15h2",
    media:"M2 5h6l2 2h8v11H2z",
    control:"M8 2h4v4H8z M2 14h4v4H2z M14 14h4v4h-4z M10 6v4H4v4 M10 10h6v4",
    network:"M2 14h3l3-8 4 11 4-8h3",
    failure:"M10 2 19 18H1z M10 7v5 M10 14v1",
  };
  const html = (tag, value, className) => {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (className) el.className = className;
    return el;
  };
  const vector = (tag, attributes = {}, value) => {
    const element = document.createElementNS(ns, tag);
    for (const [key, val] of Object.entries(attributes)) element.setAttribute(key, val);
    if (value !== undefined) element.textContent = value;
    return element;
  };
  const btn = (label, action, active) => {
    const el = html("button",label);
    el.type = "button";
    if (active !== undefined) el.setAttribute("aria-pressed",String(active));
    el.addEventListener("click",action);
    return el;
  };
  const interactive = (el,label,action) => {
    el.classList.add("arch-target");
    el.setAttribute("tabindex","0");
    el.setAttribute("role","button");
    el.setAttribute("aria-label",label);
    el.append(vector("title",{},label));
    el.addEventListener("click",action);
    el.addEventListener("keydown",e=>{
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); action(); }
    });
  };
  const detail = html("aside",undefined,"arch-detail");
  detail.setAttribute("aria-live","polite");
  const heading = html("div",undefined,"arch-heading");
  const side = html("nav",undefined,"arch-nav");
  side.setAttribute("aria-label","Capítulos de arquitetura");
  const panel = html("div",undefined,"arch-content");
  const layout = html("div",undefined,"arch-layout");
  layout.append(side,panel);
  root.append(heading,layout);

  let chapterIndex=0, viewIndex=0, stepIndex=0, selectedProfile=0, zoom=1, expanded=false;
  let svg, canvas, stage;
  const stepControls = html("div",undefined,"arch-step-controls");

  function inspect(title, description, source, label="") {
    detail.replaceChildren(html("div",label || "INSPEÇÃO","arch-kicker"),html("h3",title),html("p",description));
    if (source) detail.append(html("code",source));
  }
  function inspectNode(id) {
    const n=nodes[id];
    inspect(n.title,n.detail,n.source,n.subtitle);
  }
  function inspectLink(s) {
    inspect(s.label,s.detail,s.technical,
      nodes[s.from].title + (s.from===s.to ? " · operação interna" : " → " + nodes[s.to].title));
  }

  function newSvg(width,height,title,subtitle) {
    svg=vector("svg",{viewBox:`0 0 ${width} ${height}`,width,height,role:"group","aria-label":title});
    svg.append(vector("title",{},title));
    const defs=vector("defs");
    for (const [key,color] of Object.entries(colors)) {
      const marker=vector("marker",{id:"arch-arrow-"+key,viewBox:"0 0 10 10",refX:9,refY:5,markerWidth:7,markerHeight:7,orient:"auto-start-reverse"});
      marker.append(vector("path",{d:"M0 0L10 5 0 10z",fill:color}));
      defs.append(marker);
    }
    svg.append(defs,vector("rect",{width,height,rx:14,fill:"#101923"}),
      vector("text",{x:26,y:36,fill:"#eef5fb","font-size":19,"font-weight":700},title));
    if(subtitle) svg.append(vector("text",{x:26,y:58,fill:"#a7b9cb","font-size":13},subtitle));
    svg.setAttribute("data-width",width);
    svg.setAttribute("data-height",height);
    return svg;
  }
  function textAt(x,y,text,attrs={}) {
    return vector("text",{x,y,fill:"#e9f1f8","font-size":15,...attrs},text);
  }
  function lines(text, limit) {
    const rows=[""];
    for (const word of text.split(" ")) {
      const last=rows.length-1;
      if (rows[last] && (rows[last]+" "+word).length>limit) rows.push(word);
      else rows[last]+=(rows[last]?" ":"")+word;
    }
    return rows;
  }
  function textLines(group,x,y,label,limit,attrs={},spacing=16) {
    lines(label,limit).forEach((row,i)=>group.append(textAt(x,y+i*spacing,row,attrs)));
  }
  function card(id,b,active=true) {
    const n=nodes[id], color=palette[n.kind], g=vector("g",{opacity:active?1:.48});
    g.append(vector("rect",{x:b.x,y:b.y,width:b.w,height:b.h,rx:9,fill:"#182737",stroke:color,"stroke-width":1.3}),
      vector("path",{d:icon[n.kind],transform:`translate(${b.x+12} ${b.y+12})`,fill:"none",stroke:color,"stroke-width":1.35,"stroke-linejoin":"round","stroke-linecap":"round"}));
    textLines(g,b.x+40,b.y+23,n.title,Math.max(13,Math.floor((b.w-43)/8.4)),{"font-weight":700},15);
    textLines(g,b.x+12,b.y+b.h-27,n.subtitle,Math.floor((b.w-24)/6.7),{fill:"#b2c4d5","font-size":12},14);
    interactive(g,n.title,()=>inspectNode(id));
    svg.append(g);
  }
  function arrow(s,points,labelX,labelY,{dim=false,highlight=false,limit=18,action}={}) {
    const g=vector("g",{class:"arch-connection",opacity:dim?.69:1});
    const p=points.map((pos,i)=>(i?"L":"M")+pos[0]+" "+pos[1]).join(" ");
    const type=s.type || "request", color=colors[type];
    if(highlight) g.classList.add("arch-current-path");
    g.append(vector("path",{d:p,stroke:"transparent","stroke-width":18,fill:"none"}),
      vector("path",{d:p,stroke:color,"stroke-width":highlight?3:1.75,fill:"none","marker-end":"url(#arch-arrow-"+type+")",
        ...(type==="response"||type==="dependency"?{"stroke-dasharray":"7 4"}:{})}));
    if(labelX!==null) textLines(g,labelX,labelY,s.label,limit,{fill:color,"font-size":highlight?14:12.4,"font-weight":highlight?700:500,"text-anchor":"middle","paint-order":"stroke",stroke:"#101923","stroke-width":4,"stroke-linejoin":"round"});
    interactive(g,nodes[s.from].title+" → "+nodes[s.to].title+" · "+s.label,action||(()=>inspectLink(s)));
    svg.append(g);
  }
  function topology(v,title) {
    newSvg(1000,345,title,"VPS remota à esquerda · Edges locais no centro · consumidor à direita");
    const positions={origin:{x:36,y:151,w:205,h:90},edge1:{x:397,y:104,w:205,h:88},
      edge2:{x:397,y:235,w:205,h:88},client:{x:758,y:151,w:205,h:90}};
    const s=v.edges[0];
    if(s.from==="client" && s.to==="origin") {
      arrow(s,[[860,151],[860,84],[138,84],[138,151]],500,77,{limit:40});
    } else for(const e of v.edges) {
      const edgeId=e.from.startsWith("edge")?e.from:e.to;
      const y=positions[edgeId].y+43;
      const lane=edgeId==="edge2"?218:174;
      if(e.to==="origin") arrow(e,[[397,y],[319,y],[319,lane],[241,lane]],edgeId==="edge2"?277:319,edgeId==="edge2"?lane-10:y-10);
      else if(e.from==="client") arrow(e,[[758,lane],[684,lane],[684,y],[602,y]],edgeId==="edge2"?721:681,edgeId==="edge2"?lane-26:y-10,{limit:edgeId==="edge2"?10:18});
      else arrow(e,[[602,y],[683,y],[683,lane],[758,lane]],682,y-10);
    }
    for(const [id,b] of Object.entries(positions)) card(id,b,v.active.includes(id));
  }
  function boxGroup(x,y,w,h,title,kind) {
    svg.append(vector("rect",{x,y,width:w,height:h,rx:10,fill:"none",stroke:palette[kind],"stroke-width":1,"stroke-dasharray":"6 5",opacity:.7}),
      textAt(x+11,y+19,title,{fill:palette[kind],"font-size":12,"font-weight":700}));
  }
  function flow(v,title) {
    const state=v.ids[0]==="received";
    const queue=v.label==="Fila compartilhada" || v.label==="Entrega na fila";
    const groups=v.boxes||[];
    const width=1120, rowHeight=146, columns=state?5:4, base=groups.length?149:105;
    const height=state?410:queue?345:base+Math.ceil(v.ids.length/columns)*rowHeight-22;
    newSvg(width,height,title,state?"Estados persistidos no SQLite":"Selecione um componente ou uma conexão para inspecionar");
    const positions={};
    v.ids.forEach((id,i)=>{
      const col=i%columns, row=Math.floor(i/columns);
      const shift=(!state&&!queue&&!groups.length&&v.ids.length<4)?(4-v.ids.length)*138:0;
      positions[id]={x:32+shift+col*(state?217:276),y:base+row*rowHeight,w:state?165:220,h:78};
    });
    if(state){
      positions.failed.x=positions.processing.x;
      positions.removing.x=positions.published.x;
    }
    if(queue) {
      const x=positions.client.x;
      Object.assign(positions,{generator:{x,y:221,w:220,h:78},netem:{x:446,y:163,w:220,h:78},edge1:{x:860,y:163,w:220,h:78}});
    }
    groups.forEach((g,i)=>{
      const boxes=v.ids.slice(g.from,g.to+1).map(id=>positions[id]);
      const inset=i%2?16:23, top=i%2?25:51;
      const minX=Math.min(...boxes.map(b=>b.x))-inset, minY=Math.min(...boxes.map(b=>b.y))-top;
      boxGroup(minX,minY,Math.max(...boxes.map(b=>b.x+b.w))-minX+inset,
        Math.max(...boxes.map(b=>b.y+b.h))-minY+12,g.title,g.kind);
    });
    for(const e of v.edges) {
      const a=positions[e.from], b=positions[e.to], ay=a.y+a.h/2, by=b.y+b.h/2;
      let points,x,y,limit=13;
      if(a.x===b.x) {
        x=a.x+a.w/2;
        points=[[x,a.y+a.h],[x,b.y]];
        x+=30; y=(a.y+a.h+b.y)/2-4;
      } else {
        const right=a.x<b.x, ax=right?a.x+a.w:a.x, bx=right?b.x:b.x+b.w;
        x=(ax+bx)/2; y=ay-13;
        if(queue && ay!==by) {
          const lower=ay>by;
          const clientY=right?ay:by;
          const queueY=(right?by:ay)+(right?(lower?16:-16):(lower?-16:16));
          const bend=clientY<200?360:384;
          const startY=right?clientY:queueY, endY=right?queueY:clientY;
          limit=24; y=clientY-10; x=326;
          points=[[ax,startY],[bend,startY],[bend,endY],[bx,endY]];
        }
        else points=[[ax,ay],[x,ay],[x,by],[bx,by]];
      }
      if(queue && ay===by) limit=25;
      arrow(e,points,x,a.x!==b.x&&!queue?Math.min(a.y,b.y)-15:y,{limit});
    }
    for(const id of v.ids) card(id,positions[id]);
  }

  function system(title) {
    newSvg(1370,1085,title,"Mapa lógico de implantação · selecione uma caixa ou conexão");
    const box = (x,y,w=162,h=78) => ({x,y,w,h});
    const section = (y,title,caption) => {
      svg.append(vector("line",{x1:26,x2:1344,y1:y,y2:y,stroke:"#34485c"}),
        textAt(27,y+26,title,{"font-size":17,"font-weight":700}),
        textAt(27,y+47,caption,{fill:"#a7b9cb","font-size":13}));
    };
    const connect = (from,to,label,description,type,points,x,y,limit=24) =>
      arrow({from,to,label,detail:description,type},points,x,y,{limit});
    const band = (x,y,w,h,label,color) =>
      boxGroup(x,y,w,h,label,color);
    const cards = entries => {
      for(const [id,x,y,w,h] of entries) card(id,box(x,y,w,h));
    };

    section(72,"Entrega de vídeo","As setas verdes seguem a resposta de mídia. O consumidor inicia o pedido HTTP em sentido inverso.");
    band(27,137,456,212,"VPS REMOTA · Debian e Docker Engine","infra");
    band(606,137,737,225,"ESTAÇÃO LOCAL · Docker Desktop e navegador","infra");
    connect("origin","proxy","HTTP :8080","O Origin escuta na porta 80 do contêiner, publicada em :8080 no loopback da VPS.","response",[[211,285],[300,285]],255,266);
    connect("proxy","client","HTTPS direto · :443","Quando o navegador seleciona Origin direto, o vhost de mídia entrega os objetos pela Internet.","response",[[385,246],[385,198],[1230,198],[1230,246]],805,186,36);
    connect("proxy","edge1","HTTPS · Internet","No modo normal, o Edge 01 valida o certificado e consulta o Origin por HTTPS quando precisa preencher o cache.","response",[[462,274],[542,274],[542,248],[632,248]],542,235);
    connect("proxy","edge2","HTTPS · Internet","O Edge 02 tem o próprio cache e pode consultar o mesmo upstream independente do Edge 01.","response",[[462,305],[542,305],[542,322],[632,322]],542,341);
    connect("edge1","ingress","HTTP :80","A entrada TCP encaminha a conexão ao Edge 01 na bridge interna lab.","response",[[794,248],[856,248],[856,270],[925,270]],859,235);
    connect("edge2","ingress","HTTP :80","A entrada TCP encaminha a conexão ao Edge 02 na bridge interna lab.","response",[[794,322],[856,322],[856,304],[925,304]],858,341);
    connect("ingress","client","loopback","O navegador usa :47181 ou :47182. A entrada apenas encaminha TCP, preservando a resposta HTTP.","response",[[1090,285],[1173,285]],1130,270);
    cards([["origin",49,246],["proxy",300,246],["edge1",632,211,162,70],["edge2",632,288,162,70],["ingress",925,246,165],["client",1173,246,150]]);

    section(383,"Publicação e armazenamento na VPS","A publicação é produzida antes da entrega. Os arquivos HLS ficam disponíveis para leitura no Origin.");
    band(27,452,1316,138,"ADMINISTRAÇÃO · MEDIA MANAGER E VOLUMES DO COMPOSE","media");
    connect("operator","manager","HTTPS :443","O administrador usa o vhost HTTPS autenticado. O Nginx do host encaminha ao Manager pelo loopback :8083.","control",[[211,529],[289,529]],250,512);
    connect("manager","ffmpeg","processo filho","O worker lança FFmpeg e ffprobe com tempo e recursos limitados.","control",[[451,529],[540,529]],495,512);
    connect("ffmpeg","media","grava HLS","As saídas são escritas em staging. Após a validação, o Manager publica o diretório versionado no volume media.","dependency",[[702,529],[804,529]],752,512);
    connect("manager","sqlite","SQLite · estado /state","O volume catalog conserva catálogo, metadados e fontes de upload. O Manager confirma a publicação no SQLite.","dependency",[[371,568],[371,607],[1178,607],[1178,568]],775,627);
    cards([["operator",49,490],["manager",289,490],["ffmpeg",540,490],["media",804,490],["sqlite",1090,490,176]]);

    section(657,"Controle, clientes e experimentos","O FastAPI hospeda o Controller. O Runner roda no Debian WSL2 e opera os auxiliares pelo workspace.");
    band(27,725,1316,145,"ESTAÇÃO LOCAL · PLANO DE CONTROLE","control");
    connect("client","portal","HTTP :8090","A entrada TCP encaminha a porta publicada :8090 ao FastAPI na porta :8000 da bridge.","control",[[211,804],[289,804]],250,786);
    connect("portal","controller","Python","O Controller executa no mesmo processo do portal e retorna a seleção da sessão.","control",[[451,804],[540,804]],495,786);
    connect("portal","workspace","JSON de comandos e recibos","A API valida o comando antes de gravar. O Runner publica recibos e estado no workspace; o portal consulta esses arquivos.","dependency",[[370,843],[370,857],[891,857],[891,843]],645,901);
    connect("workspace","runner","arquivos","O Runner consome comandos e registra estado, recibos e resultados no filesystem Linux.","control",[[979,804],[1090,804]],1034,786);
    cards([["client",49,765],["portal",289,765],["controller",540,765],["workspace",803,765,176],["runner",1090,765,232]]);
    band(27,924,1316,133,"ATIVAÇÃO SOB CONTROLE DO RUNNER · COMPONENTES LOCAIS","network");
    connect("generator","netem","HTTP · bridge lab","Os clientes virtuais fazem GETs de mídia. Quando o perfil cobre seus fluxos, compartilham a classe com o player.","request",[[303,1001],[403,1001]],351,983);
    connect("netem","edge1","enlace local","A fila fica no namespace local verificado. O sentido define que tráfego é tratado.","control",[[610,1001],[742,1001]],674,983);
    connect("edge1","gateway","HTTP · gateway","Na preparação e na demanda WAN autorizada, o Edge usa o gateway para chegar à VPS por HTTPS. O caminho normal aparece na faixa de entrega.","control",[[945,1001],[1075,1001]],1010,983,27);
    cards([["generator",49,962,254],["netem",403,962,207],["edge1",742,962,203],["gateway",1075,962,247]]);
  }

  function sequence(v,title) {
    const width=v.ids.length>4?1200:1010, interval=65, start=191, height=start+v.steps.length*interval+12;
    newSvg(width,height,title,"Sequência UML · o tempo avança de cima para baixo");
    const lane={};
    v.ids.forEach((id,i)=>{
      const x=width*(i+.5)/v.ids.length;
      lane[id]=x;
      svg.append(vector("line",{x1:x,x2:x,y1:162,y2:height-19,stroke:"#597286","stroke-width":1.4,"stroke-dasharray":"5 5"}));
      card(id,{x:x-84,y:83,w:168,h:78},v.steps.some(s=>s.from===id || s.to===id));
    });
    v.steps.forEach((s,i)=>{
      const a=lane[s.from], b=lane[s.to], y=start+i*interval;
      const internal=a===b;
      const points=internal?[[a,y],[a+23,y],[a+23,y+18],[a,y+18]]:[[a,y],[b,y]];
      arrow(s,points,internal?null:(a+b)/2,internal?y+13:y-9,{
        limit:Math.max(19,Math.floor(Math.abs(a-b)/6.7)),dim:i!==stepIndex,highlight:i===stepIndex,
        action:()=>moveStep(i,false),
      });
      if(internal) {
        // A anotação da chamada interna usa âncora lateral.
        const g=svg.lastElementChild;
        const onLeft=a>width*.8;
        const attrs={"text-anchor":onLeft?"end":"start",fill:colors[s.type],"font-size":13,"paint-order":"stroke",stroke:"#101923","stroke-width":4};
        textLines(g,a+(onLeft?-9:33),y+13,s.label,onLeft?36:Math.max(20,Math.floor((width-a-40)/7.5)),attrs);
      }
    });
  }

  function activity(v,title) {
    const width=1000,start=108,gap=77,height=start+gap*v.steps.length+24;
    newSvg(width,height,title,"Atividades · selecione uma etapa para ver responsável, ação e interface");
    const lane=410;
    svg.append(vector("circle",{cx:lane,cy:79,r:7,fill:palette.control}));
    v.steps.forEach((s,i)=>{
      const y=start+i*gap, special=s.type==="failure";
      const x=special?660:195;
      const g=vector("g",{opacity:i===stepIndex?1:.72});
      if(special) {
        svg.append(vector("path",{d:`M${lane+17} ${y-21}H${x+120}V${y}`,stroke:palette.failure,fill:"none","marker-end":"url(#arch-arrow-failure)"}));
      } else {
        svg.append(vector("path",{d:`M${lane} ${y-22}V${y}`,stroke:palette.control,fill:"none","marker-end":"url(#arch-arrow-control)"}));
      }
      if(v.steps[i+1]?.type==="failure") {
        svg.append(vector("path",{d:`M${lane} ${y+51}V${y+56} M${lane} ${y+74}V${y+gap*2-22}`,stroke:palette.control,fill:"none"}));
        svg.append(vector("path",{d:`M${lane} ${y+53}l17 12-17 12-17-12z`,fill:"#231d37",stroke:palette.control}));
      }
      const color=special?palette.failure:colors[s.type]||palette.control;
      g.append(vector("rect",{x,y,width:special?286:430,height:51,rx:10,fill:"#1b2b3b",stroke:color,"stroke-width":i===stepIndex?2.5:1.1}),
        textAt(x+15,y+21,`${i+1}. ${s.label}`,{"font-weight":700}),
        textAt(x+15,y+39,nodes[s.from].title+(s.from===s.to?"":" → "+nodes[s.to].title),{"font-size":12,fill:"#a9bccd"}));
      interactive(g,s.label,()=>moveStep(i,false));
      svg.append(g);
    });
    const end=start+gap*v.steps.length-4;
    svg.append(vector("circle",{cx:lane,cy:end,r:9,fill:"none",stroke:palette.control}),
      vector("circle",{cx:lane,cy:end,r:5,fill:palette.control}));
  }

  const examples=[
    {label:"Entrega estável", picks:[2,2,2,2], buffer:[2,5,8,9], note:"O exemplo apresenta todos os segmentos em 720p e mantém reserva de reprodução."},
    {label:"Banda reduzida", picks:[2,1,0,0], buffer:[3,2,1,3], note:"O exemplo reduz a representação quando a reposição de mídia perde ritmo; a reserva começa a se recuperar."},
    {label:"Redução e recuperação", picks:[2,0,1,2], buffer:[4,1,3,6], note:"Após recuperar a reserva, o exemplo retorna gradualmente às representações maiores."},
  ];
  function tracks(v,title) {
    const adaptive=v.adaptive, ex=examples[selectedProfile];
    newSvg(1000,adaptive?444:326,title,adaptive?"Exemplo conceitual · valores didáticos, sem medições":"Representações alinhadas · duração ilustrativa de 4 s por segmento");
    const x0=202,w=176,y0=111;
    [2,1,0].forEach((profile,i)=>{
      const y=y0+i*58;
      svg.append(textAt(27,y+18,profiles[profile][0],{"font-weight":700}),textAt(27,y+35,profiles[profile][1],{fill:"#a8b8c9","font-size":12}));
      for(let j=0;j<4;j++) {
        const x=x0+j*(w+12), active=adaptive&&profile===ex.picks[j]&&j===stepIndex;
        const selected=adaptive&&profile===ex.picks[j];
        const g=vector("g");
        g.append(vector("rect",{x,y,width:w,height:45,rx:6,fill:selected?"#214134":"#1c2b3b",
          stroke:selected?palette.media:"#557084","stroke-width":active?3:1}),
          textAt(x+w/2,y+28,"segment0000"+j+".ts",{"text-anchor":"middle","font-size":13}));
        interactive(g,profiles[profile][0]+" · segmento "+j,()=>{
          if(adaptive && selected) moveStep(j,false);
          inspect(profiles[profile][0]+" · segmento "+(j+1),
            `Abrange ${j*4}–${(j+1)*4} s. ${selected?"Representação solicitada no exemplo.":"Representação disponível no mesmo intervalo."}`,
            `${profiles[profile][0]}/segment0000${j}.ts`, "SEGMENTO HLS");
        });
        svg.append(g);
      }
    });
    for(let i=0;i<=4;i++) {
      const x=x0+i*(w+12)-(i===4?12:0);
      svg.append(vector("line",{x1:x,x2:x,y1:276,y2:284,stroke:"#a1b3c4"}),textAt(x,302,i*4+" s",{"text-anchor":"middle","font-size":13}));
    }
    if(adaptive) {
      const n=ex.buffer[stepIndex],y=343;
      svg.append(textAt(27,y+17,"Buffer de mídia",{"font-weight":700}),
        vector("rect",{x:x0,y,width:740,height:26,rx:5,fill:"#233447"}),
        vector("rect",{x:x0,y,width:n*74,height:26,rx:5,fill:"#347a60"}),
        textAt(x0+12,y+18,n+" s de reserva",{"font-size":13,"font-weight":700}),
        textAt(27,408,"Reprodução  ·  "+(n<2?"reserva baixa, mais sensível a espera":"reserva disponível neste intervalo"),{fill:"#bbcbd9","font-size":14}));
      if(v.bufferOnly) svg.querySelector("title").textContent+=" em segmentos";
    }
  }
  function treeView(v,slot) {
    const list=html("div",undefined,"arch-tree");
    const content=html("div",undefined,"arch-file");
    const wrap=html("div",undefined,"arch-explorer");
    const pick=(item)=>{
      for(const button of list.querySelectorAll("[aria-pressed='true']")) button.setAttribute("aria-pressed","false");
      content.replaceChildren(html("div",item.children?"DIRETÓRIO":"ARQUIVO","arch-kicker"),html("h3",item.name),html("p",item.detail));
      if(item.content) {
        const pre=html("pre");
        pre.append(html("code",item.content));
        content.append(pre);
      }
    };
    function branch(parent,item,depth) {
      if(item.children) {
        const d=html("details"), summary=html("summary",item.name);
        d.open=depth===0;
        summary.addEventListener("click",()=>pick(item));
        d.append(summary);
        for(const child of item.children) branch(d,child,depth+1);
        if(!item.children.length) d.append(html("p",item.detail));
        parent.append(d);
      } else {
        const button=btn(item.name,()=>{
          pick(item);
          button.setAttribute("aria-pressed","true");
        },false);
        parent.append(button);
      }
    }
    for(const item of trees[v.tree]) branch(list,item,0);
    pick(trees[v.tree][0]);
    wrap.append(list,content);
    slot.append(wrap);
  }
  function policyView(slot) {
    const tabs=html("div",undefined,"arch-tabs");
    const card=html("div",undefined,"arch-policy");
    function render(i) {
      const [name,rule,example]=policies[i];
      card.replaceChildren(html("h3",name),html("p",rule),html("div","EXEMPLO CONCEITUAL","arch-kicker"),html("p",example));
      Array.from(tabs.children).forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
    }
    policies.forEach(([label],i)=>tabs.append(btn(label,()=>render(i),i===0)));
    render(0);
    slot.append(tabs,card);
  }
  function redraw(v,scroll=false) {
    const first=canvas.scrollLeft, top=canvas.scrollTop;
    if(v.kind==="topology") topology(v,v.label);
    if(v.kind==="flow") flow(v,v.label);
    if(v.kind==="system") system(v.label);
    if(v.kind==="sequence") sequence(v,v.label);
    if(v.kind==="activity") activity(v,v.label);
    if(v.kind==="tracks") tracks(v,v.label);
    canvas.replaceChildren(svg);
    scale();
    canvas.scrollTo(first,top);
    if(scroll) {
      const y=v.kind==="sequence"?191+stepIndex*65:108+stepIndex*77;
      const relative=y*svg.getBoundingClientRect().height/Number(svg.dataset.height);
      if(relative>canvas.scrollTop+canvas.clientHeight-45 || relative<canvas.scrollTop+75) {
        canvas.scrollTop=Math.max(0,relative-canvas.clientHeight*.46);
      }
    }
  }
  function scaleBase(width) {
    const minScale=svg.getAttribute("aria-label") === "Sistema inteiro" ? .77 : .83;
    return Math.max(canvas.clientWidth-4,width*minScale);
  }
  function scale() {
    const width=Number(svg.dataset.width), height=Number(svg.dataset.height);
    const shown=Math.round(scaleBase(width)*zoom);
    svg.setAttribute("width",shown);
    svg.setAttribute("height",Math.round(height*shown/width));
  }
  function exportSvg() {
    const clone=svg.cloneNode(true);
    clone.setAttribute("width",svg.dataset.width);
    clone.setAttribute("height",svg.dataset.height);
    clone.setAttribute("font-family","system-ui, sans-serif");
    const url=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)],{type:"image/svg+xml"}));
    const a=html("a");
    a.href=url;
    a.download="minicdn-"+chapters[chapterIndex].id+"-"+(viewIndex+1)+".svg";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function moveStep(index,scroll=true) {
    const v=chapters[chapterIndex].views[viewIndex];
    const size=v.steps?.length ?? 4;
    stepIndex=Math.max(0,Math.min(size-1,index));
    redraw(v,scroll && Boolean(v.steps));
    refreshSteps(v);
    if(v.steps) inspectLink(v.steps[stepIndex]);
    else {
      const ex=examples[selectedProfile], p=profiles[ex.picks[stepIndex]][0];
      inspect("Segmento "+(stepIndex+1)+" · "+p,ex.note,"","EXEMPLO CONCEITUAL");
    }
  }
  function refreshSteps(v) {
    const size=v.steps?.length??4;
    if(!stepControls.children.length) stepControls.append(btn("← Anterior",()=>moveStep(stepIndex-1)),html("span"),btn("Próximo →",()=>moveStep(stepIndex+1)));
    const [prev,status,next]=stepControls.children;
    prev.disabled=stepIndex===0; next.disabled=stepIndex===size-1;
    status.textContent=`${stepIndex+1} de ${size}`;
  }
  function setupPan() {
    const target=canvas;
    let start;
    let moved=false;
    target.addEventListener("pointerdown",e=>{
      if(e.button!==0 || e.pointerType==="touch") return;
      start=[e.clientX,e.clientY,target.scrollLeft,target.scrollTop]; moved=false;
    });
    target.addEventListener("pointermove",e=>{
      if(!start || !(e.buttons&1)) { start=null; return; }
      const dx=e.clientX-start[0], dy=e.clientY-start[1];
      if(!moved && Math.hypot(dx,dy)<6) return;
      moved=true;
      target.scrollTo(start[2]-dx,start[3]-dy);
    });
    target.addEventListener("pointerup",()=>{start=null;});
    target.addEventListener("click",e=>{
      if(moved && e.detail!==0) { e.stopPropagation(); moved=false; }
    },true);
  }
  function expand() {
    expanded=!expanded;
    root.classList.toggle("arch-expanded",expanded);
    zoom=1;
    const toggle = stage.querySelector("[data-arch-expand]");
    toggle.textContent=expanded?"Fechar ampliação":"Ampliar";
    toggle.setAttribute("aria-pressed",String(expanded));
    if(svg) {
      scale();
      (expanded ? canvas : toggle).focus({preventScroll:true});
    }
  }
  function visual(v,slot) {
    stage=html("div",undefined,"arch-stage");
    canvas=html("div",undefined,"arch-canvas");
    canvas.tabIndex=0;
    canvas.setAttribute("aria-label","Diagrama rolável");
    const controls=html("div",undefined,"arch-tools");
    const bigger=btn(expanded?"Fechar ampliação":"Ampliar",expand,expanded);
    bigger.dataset.archExpand="";
    const zoomTo=(amount)=>{zoom=Math.max(.25,Math.min(2.5,amount)); scale();};
    controls.append(btn("−",()=>zoomTo(zoom-.2)),btn("Ajustar",()=>zoomTo(Math.min(1,(canvas.clientWidth-4)/scaleBase(Number(svg.dataset.width))))),btn("+",()=>zoomTo(zoom+.2)),bigger,btn("Exportar SVG",exportSvg));
    controls.children[0].setAttribute("aria-label","Diminuir zoom");
    controls.children[2].setAttribute("aria-label","Aumentar zoom");
    stage.append(controls);
    if(v.kind==="tracks" && v.adaptive) {
      const presets=html("div",undefined,"arch-tabs arch-presets");
      examples.forEach(({label},i)=>presets.append(btn(label,()=>{
        selectedProfile=i;
        Array.from(presets.children).forEach((el,j)=>el.setAttribute("aria-pressed",String(i===j)));
        moveStep(0,false);
      },i===selectedProfile)));
      stage.append(presets);
    }
    stage.append(canvas);
    if(v.steps || v.adaptive) {refreshSteps(v); stage.append(stepControls);}
    slot.append(stage);
    redraw(v);
    setupPan();
    if(v.steps) inspectLink(v.steps[0]);
    else if(v.adaptive) inspect("Segmento 1 · 720p",examples[selectedProfile].note,"","EXEMPLO CONCEITUAL");
    else if(v.ids) inspectNode(v.ids[0]);
    else if(v.kind==="system") inspect("Como ler o sistema","Siga a entrega na primeira faixa. A segunda mostra a publicação na VPS. Na última, explore quem seleciona destinos ou prepara o laboratório.");
    else if(v.edges) inspectLink(v.edges[0]);
    else inspect("Intervalos alinhados","Selecione o mesmo intervalo em duas faixas para comparar os caminhos dos segmentos.");
    stage.append(detail);
  }
  function table(rows) {
    const wrap=html("div",undefined,"arch-matrix");
    const t=html("table"), head=html("thead"), hr=html("tr"), body=html("tbody");
    const caption=html("caption","Mapa de interfaces");
    ["Origem","Destino","Protocolo","Porta","Interface","Finalidade"].forEach(x=>{const h=html("th",x);h.scope="col";hr.append(h);});
    head.append(hr);
    rows.forEach(row=>{const r=html("tr");r.append(...row.map(x=>html("td",x)));body.append(r);});
    t.append(caption,head,body);wrap.append(t);
    return wrap;
  }
  function render() {
    svg=null; canvas=null;
    const c=chapters[chapterIndex],v=c.views[viewIndex];
    const navTitle=html("div","CAPÍTULOS","arch-kicker");
    side.replaceChildren(navTitle,...chapters.map((item,i)=>{
      const b=btn(`${String(i+1).padStart(2,"0")}  ${item.title}`,()=>chooseChapter(i,true));
      if(i===chapterIndex) b.setAttribute("aria-current","step");
      return b;
    }));
    const title=html("h2",c.question);
    title.tabIndex=-1;
    panel.replaceChildren(html("div",`CAPÍTULO ${String(chapterIndex+1).padStart(2,"0")} · ${c.title.toUpperCase()}`,"arch-kicker"),
      title,html("p",c.description,"arch-intro"));
    if(c.views.length>1) {
      const tabs=html("div",undefined,"arch-tabs");
      tabs.setAttribute("role","group");
      tabs.setAttribute("aria-label","Visualizações do capítulo");
      c.views.forEach((item,i)=>tabs.append(btn(item.label,()=>{
        viewIndex=i; stepIndex=0; selectedProfile=0; zoom=1; render();
        panel.querySelectorAll(".arch-tabs button")[i]?.focus({preventScroll:true});
      },i===viewIndex)));
      panel.append(tabs);
    }
    if(v.kind==="tree") treeView(v,panel);
    else if(v.kind==="policies") policyView(panel);
    else {
      visual(v,panel);
      const legend=html("div",undefined,"arch-legend");
      for(const [label,type] of [["Requisição e infraestrutura","infra"],["Resposta e mídia","media"],["Controle","control"],["Rede emulada","network"],["Falha","failure"],["Dependência","muted"]]) {
        const item=html("span",label);
        item.dataset.kind=type;
        legend.append(item);
      }
      panel.append(legend);
    }
    if(c.facts) {
      const items=html("div",undefined,"arch-facts");
      c.facts.forEach(([head,body])=>{
        const item=html("div");item.append(html("h3",head),html("p",body));items.append(item);
      });
      panel.append(items);
    }
    if(c.interfaces) panel.append(table(c.interfaces));
    if(c.related) {
      const related=html("div",undefined,"arch-related");
      related.append(html("span","Explore também"));
      c.related.forEach(id=>{
        const i=chapters.findIndex(item=>item.id===id);
        related.append(btn(chapters[i].title,()=>chooseChapter(i,true)));
      });
      panel.append(related);
    }
  }
  function chooseChapter(index,focus=false) {
    chapterIndex=index;viewIndex=0;stepIndex=0;selectedProfile=0;zoom=1;
    root.classList.remove("arch-expanded");
    expanded=false;
    render();
    if(focus) panel.querySelector("h2").focus();
  }
  const pageTitle = html("h1","Arquitetura");
  pageTitle.id = "architecture-heading";
  pageTitle.tabIndex = -1;
  root.setAttribute("aria-labelledby",pageTitle.id);
  heading.append(pageTitle,html("p","Explore a Mini-CDN do Origin na VPS ao player.","arch-intro"));
  window.addEventListener("resize",()=>{if(svg && canvas.clientWidth) scale();});
  root.addEventListener("keydown",e=>{if(e.key==="Escape"&&expanded) expand();});
  new ResizeObserver(()=>{if(svg && canvas.clientWidth) scale();}).observe(root);
  chooseChapter(0);
})();
