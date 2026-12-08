"use strict";
window.miniCdnArchitecture = (() => {
  const node = (title, subtitle, kind, detail, source = "") => ({title, subtitle, kind, detail, source});
  const nodes = {
    origin: node("Origin remoto", "VPS · Nginx", "infra", "Entrega playlists e segmentos publicados. O proxy HTTPS do host encaminha os pedidos de mídia para o Nginx do contêiner.", "origin/nginx.conf"),
    edge1: node("Edge 01", "Nginx · cache independente", "infra", "Usa o template de Edge com identidade, configuração e volume próprios. No uso normal consulta o Origin direto por HTTPS em caso de MISS.", "edges/nginx.conf.template"),
    edge2: node("Edge 02", "Nginx · cache independente", "infra", "Mesma implementação do Edge 01, com outro processo e outro volume. Pode ter entradas e prazos diferentes para a mesma URL. Os volumes edge1 e edge2 são montados em /var/cache/nginx; os arquivos do cache principal ficam no subdiretório hls.", "edges/nginx.conf.template"),
    client: node("Navegador", "Portal · player HLS", "infra", "Executa JavaScript e HLS.js, solicita mídia ao destino escolhido e apresenta o vídeo. O FastAPI do portal não carrega os corpos HLS.", "portal/static/portal.mjs"),
    proxy: node("Nginx de entrada", "Host Debian · TLS :443", "infra", "Termina o TLS. O vhost de mídia encaminha /videos/ para loopback :8080 e /api/v1/catalog para :8083. O vhost administrativo encaminha para :8083 com Basic Auth. HTTP :80 atende ACME e redireciona os demais acessos.", "docs/deployment-vps.md"),
    manager: node("Media Manager", "Contêiner · FastAPI :8000", "control", "Recebe uploads, mantém a fila e publica mídia versionada. O catálogo administrativo exige autenticação. O catálogo público é limitado a consultas de publicações.", "media-manager/app/main.py"),
    ffmpeg: node("FFmpeg e ffprobe", "Processos filhos do Manager", "media", "FFmpeg produz H.264/AAC e segmentos MPEG-TS com playlists VOD. ffprobe examina a entrada e os objetos produzidos, incluindo codecs, dimensões e alinhamento.", "media-manager/app/adaptive.py · media-manager/app/transcoder.py"),
    media: node("Volume media", "/media · HLS publicado", "media", "O Manager escreve staging e public/videos. O Origin monta o volume somente leitura e resolve /videos/ sob /media/public.", "compose.yml · origin/nginx.conf"),
    sqlite: node("Volume catalog", "/state · SQLite e uploads", "media", "Contém catalog.sqlite3 e uploads. O Manager acessa o SQLite localmente. O Nginx de mídia lê arquivos HLS diretamente do outro volume.", "media-manager/app/config.py · media-manager/app/catalog.py"),
    operator: node("Operador", "Navegador administrativo", "infra", "Envia o vídeo e os parâmetros de publicação pelo painel de administração. Acompanha o estado pelo identificador retornado ao aceitar o upload.", "media-manager/templates/index.html"),
    portal: node("Portal FastAPI", "Contêiner · porta :8000", "control", "Recebe HTTP na porta 8000 da bridge lab, encaminhada pela entrada TCP publicada em 8090. Entrega HTML e recursos estáticos. No mesmo processo, expõe rotas do Controller e do laboratório. Valida comandos do laboratório e publica recibos e resultados.", "portal/app.py · portal/lab/api.py"),
    controller: node("Controller", "Módulo do FastAPI", "control", "Mantém sessões, reservas, observações e decisões recentes em memória. Retorna a rota, não retransmite segmentos. As decisões e reservas usam a mesma seção crítica.", "portal/controller/core.py · portal/controller/policies.py"),
    runner: node("Experiment Runner", "Processo Python no Debian WSL2", "control", "Iniciado pela plataforma no host local. Lê comandos validados no workspace e coordena Compose, gerador, cache, gateway e filas. O portal não usa Docker socket.", "scripts/platform.sh · scripts/experiment.py · scripts/experiment_docker.py"),
    workspace: node("Workspace Linux", "Comandos · recibos · registros", "media", "O Runner e o portal usam diretórios montados para trocar JSON. O portal grava comandos em /experiment-inbox e lê o estado e os resultados publicados.", "portal/lab/api.py · portal/lab/contract.py"),
    generator: node("Gerador HTTP", "Contêiner · clientes virtuais", "control", "Executa consumidores assíncronos com limites de concorrência e demanda. Baixa objetos HLS de uma qualidade fixa, registra HTTP e não decodifica vídeo.", "generator/ · docs/loadgen.md"),
    ingress: node("Entrada TCP", "Contêiner · binds de loopback", "infra", "Encaminha conexões às portas 80 dos Edges na bridge interna. Preserva o HTTP e permite que o navegador alcance a fila do mesmo caminho local do gerador.", "scripts/controller_ingress.py"),
    gateway: node("Gateway WAN", "Contêiner · acesso experimental", "control", "Controla destinos e pedidos GET/HEAD com uma janela de admissão. A conexão externa para o Origin é HTTPS. Na entrega cotidiana o Edge consulta a VPS diretamente; os MISS dos virtuais rápidos têm proteção própria.", "compose.wan.yml · scripts/wan_gateway.py · scripts/experiment_quick.py"),
    netem: node("Filas no kernel", "tc · NetEm no lado local", "network", "O auxiliar entra no namespace validado e usa NET_ADMIN para configurar a fila e os filtros. O limite é agregado para os consumidores que cruzam a classe. Uma geração de perfil fica ativa por vez.", "scripts/experiment_network.py · scripts/netem/lab.py"),
    cache: node("Cache Nginx", "Arquivos hash · metadados em memória", "media", "O Nginx usa proxy_cache_path com levels=1:2 e keys_zone. Arquivos são nomeados a partir do hash da chave, não pelo caminho HLS. A chave base é $edge_origin|$uri e a variação aplicável é considerada pelo Nginx.", "edges/nginx.conf.template"),
    hls: node("HLS.js", "JavaScript · Media Source Extensions", "media", "Carrega playlists, baixa segmentos e alimenta buffers MSE no caminho suportado pelo navegador. O elemento de vídeo apresenta os quadros e expõe eventos para a instrumentação.", "portal/static/portal.mjs · portal/static/session.mjs"),
    video: node("Elemento de vídeo", "Decodificação · apresentação", "media", "O navegador decodifica as amostras e apresenta áudio e vídeo. O portal distingue o evento playing do primeiro quadro apresentado quando requestVideoFrameCallback está disponível.", "portal/static/session.mjs"),
    data: node("Publicação HLS", "Playlists e segmentos MPEG-TS", "media", "A playlist mestre descreve as variantes. A playlist de uma qualidade descreve a sequência de segmentos. Caminhos relativos são resolvidos a partir da URL da playlist que os referencia.", "media-manager/app/adaptive.py · origin/nginx.conf"),
  };
  const step = (from, to, label, detail, type = "request", technical = "") => ({from, to, label, detail, type, technical});
  const view = (label, kind, properties) => ({label, kind, ...properties});
  const flow = (label, ids, edges, boxes) => view(label, "flow", {ids, edges, boxes});
  const seq = (label, ids, steps) => view(label, "sequence", {ids, steps});
  const track = "/videos/<id>/<versão>/720p/segment00000.ts";
  const get = (to, label) => step("client", to, label, "O player solicita o segmento a partir da URI da playlist de representação.", "request", "GET " + track);
  const upstream = step("edge1", "origin", "GET do mesmo objeto · HTTPS", "O Edge encaminha ao Origin com SNI, certificado validado e pool de conexões persistentes.", "request", "GET " + track + " · HTTPS :443");
  const read = step("origin", "origin", "Lê o segmento publicado", "O Nginx lê o objeto no volume /media sem iniciar transcodificação.", "local", "/media/public" + track);
  const body = step("origin", "edge1", "200 · corpo MPEG-TS", "O Origin devolve o segmento ao proxy.", "response", "Content-Type: video/mp2t");
  const edgeBody = (state, detail) => step("edge1", "client", "200 · " + state, detail, "response", "X-Cache-Status: " + state);
  const http = [
    seq("Origin direto", ["origin","edge1","client"], [
      get("origin", "GET do segmento · HTTPS"),
      read,
      step("origin", "client", "200 · corpo MPEG-TS", "O navegador recebe o objeto pelo HTTPS do Origin; o Edge não participa.", "response", "Content-Type: video/mp2t"),
    ]),
    seq("Edge sem cache", ["origin","edge1","client"], [
      get("edge1", "GET do segmento · HTTP"),
      step("edge1","edge1","Cache experimental desativado","A localização encaminha ao upstream sem armazenar a resposta.","local","proxy_cache off"),
      upstream, read, body, edgeBody("DISABLED","O Edge entrega a resposta como proxy."),
    ]),
    seq("Cache frio · MISS", ["origin","edge1","client"], [
      get("edge1", "GET do segmento · HTTP"),
      step("edge1","edge1","Sem entrada reutilizável","O Edge consulta a chave e precisa buscar a resposta inicial.","local","proxy_cache_key \"$edge_origin|$uri\""),
      upstream, read, body,
      step("edge1","edge1","Armazena a resposta elegível","O preenchimento depende dos cabeçalhos, do status e das regras do cache.","local"),
      edgeBody("MISS","A resposta vai ao navegador. O objeto elegível pode atender a um pedido futuro."),
    ]),
    seq("Cache quente · HIT", ["origin","edge1","client"], [
      get("edge1", "GET do segmento · HTTP"),
      step("edge1","edge1","Encontra entrada fresca","A chave e a variante correspondem ao pedido atual.","local"),
      step("edge1","edge1","Recupera o objeto","O Edge lê o corpo armazenado localmente.","local"),
      edgeBody("HIT","O Edge entrega o objeto a partir do próprio cache, sem GET ao Origin."),
    ]),
  ];

  const chapter = (id, title, question, description, views, extra = {}) => ({id,title,question,description,views,...extra});
  const edgeRequest = id => step("client", id, "HTTP · loopback", "O navegador usa a porta do Edge. A entrada TCP encaminha à porta 80 na bridge interna.");
  const originRequest = id => step(id, "origin", "HTTPS · :443", "O Nginx do Edge consulta a origem remota por TCP/TLS quando a entrada não pode atender o pedido.");
  const overview = (label, edges, active) => view(label, "topology", {edges,active});
  const upload = [
    step("operator","manager","POST /api/media · HTTPS","Recebe multipart autenticado após o proxy TLS. Reserva ID, versão e vaga no catálogo.","request","POST /api/media"),
    step("manager","manager","Valida e grava a entrada","Confere campos multipart, corpo, assinatura MP4, tamanho e espaço. Grava em /state/uploads. A validação profunda com ffprobe ocorre no job.","local"),
    step("manager","sqlite","Registra metadados e fila","Atualiza a linha de recebido para aguardando, com os atributos da entrada.","control"),
    step("manager","operator","202 · ID e URL de estado","O processamento prossegue no worker do Manager.","response"),
    step("manager","ffmpeg","Inicia processamento","O job assume a entrada, marca processando e inicia o FFmpeg com limites de tempo e recursos.","control"),
    step("ffmpeg","media","Gera variantes e playlists","ffprobe verifica a entrada. FFmpeg codifica H.264/AAC, segmenta em .ts e escreve index.m3u8 por representação em staging.","request"),
    step("manager","ffmpeg","Valida as saídas com ffprobe","Confere codecs, raster e limites dos segmentos. No adaptativo, valida alinhamento e gera master.m3u8.","control"),
    step("manager","media","Publica o diretório versionado","Marca publicando; move staging/<id> para public/videos/<id>/<versão> depois de validar.","control"),
    step("manager","sqlite","Confirma estado publicado","Confirma metadados no SQLite e torna a publicação elegível ao catálogo público.","control"),
    step("origin","media","Lê o arquivo publicado","Uma solicitação a /videos/ é resolvida no volume; o Manager não participa da entrega do segmento.","request"),
  ];
  const state = (title, subtitle, detail, kind = "control") => node(title, subtitle, kind, detail, "media-manager/app/catalog.py · media-manager/app/jobs.py");
  Object.assign(nodes, {
    received: state("recebido","Reserva e upload","Identidade e vaga reservadas. O conteúdo ainda passa pela recepção e validação."),
    waiting: state("aguardando","Fila persistida","Entrada aceita, disponível para o worker."),
    processing: state("processando","Worker de mídia","Codifica e valida em staging."),
    publishing: state("publicando","Transição recuperável","A publicação pode ser retomada se o diretório já tiver sido movido e a confirmação SQL faltar."),
    published: state("publicado","Elegível ao catálogo","O arquivo é servido pelo Origin na rota pública da versão.","media"),
    failed: state("falhou","Erro persistido","O catálogo administrativo permite observar o erro. O registro não entra no catálogo público.","failure"),
    removing: state("removendo","Remoção pendente","A fase de remoção é retomável antes de apagar o registro."),
    lookup: node("Consulta de cache","Chave + variante", "media","Verifica se a resposta existente corresponde ao pedido e ainda pode ser reutilizada.","edges/nginx.conf.template"),
    source: node("Fonte da sessão","Manual ou automática","control","Em modo automático o portal reserva o destino com /api/sessions. A seleção manual do Origin usa o endereço HTTPS configurado.","portal/static/portal.mjs"),
    manifest: node("Playlist mestre","master.m3u8","media","Anuncia as representações de uma publicação adaptativa. Em publicação fixa, o acesso começa em index.m3u8.","media-manager/app/adaptive.py"),
    variant: node("Playlist da qualidade","index.m3u8","media","Contém EXTINF e os caminhos relativos dos segmentos da representação.","media-manager/app/transcoder.py"),
    buffer: node("SourceBuffer","MSE · mídia temporária","media","O player insere amostras no buffer de mídia do navegador. A ocupação mede segundos contíguos disponíveis após a posição atual.","portal/static/session.mjs"),
    eligible: node("Candidatos elegíveis","Destino · mídia · saúde · vaga","control","Filtra autorização, processo, diagnóstico de mídia, catálogo com versão e qualidade e capacidade. Uma sonda sem cache pode falhar com o upstream indisponível mesmo com objetos armazenados.","portal/controller/core.py"),
    policy: node("Política","Ordenação entre elegíveis","control","Compara somente candidatos elegíveis e registra a decisão, medições e eventuais fallbacks.","portal/controller/policies.py"),
    reservation: node("Reserva e destino","URL · afinidade da sessão","control","A decisão reserva vaga antes do primeiro segmento. Heartbeat padrão de 5 s renova TTL de 20 s; encerramento ou expiração liberam a vaga.","portal/controller/api.py · portal/controller/core.py"),
    fault: node("Falha percebida","Erro de entrega","failure","O player registra o erro e solicita reatribuição no fluxo previsto. O Controller exige evidência e verifica a elegibilidade da alternativa.","portal/static/portal.mjs"),
    restart: node("Reinicializa o HLS","Mesma publicação · posição pedida","media","Com reatribuição confirmada, o navegador inicia uma nova carga da mesma mídia no Edge alternativo e tenta retomar da posição registrada.","portal/static/portal.mjs"),
    denied: node("Recusa ou falha","Sem retomada confirmada","failure","Sem confirmação da falha, rota elegível ou sucesso do novo player, a recuperação pode não ocorrer. A reatribuição é limitada e não migra por melhoria oportunista de custo.","portal/controller/core.py"),
    host: node("Debian na VPS","Host · Docker Engine","infra","O Nginx de entrada roda no sistema operacional. Docker Compose mantém Origin e Manager; volumes persistentes separam mídia e estado.","compose.yml · docs/deployment-vps.md"),
    windows: node("Estação Windows","Navegador · Docker Desktop","infra","O navegador usa binds de loopback. O Debian WSL2 hospeda o workspace e executa o Runner, que opera o Docker Engine Linux do Docker Desktop.","scripts/platform.sh"),
    bridge: node("Bridges Docker","lab · outside","infra","A bridge lab interna interliga os serviços do laboratório. Outside fornece saída aos Edges no modo normal e ao gateway experimental. A entrada TCP liga as portas de loopback aos destinos internos.","scripts/experiment_docker.py · compose.wan.yml · compose.wan-normal.yml"),
  });
  const link = (a,b,label,detail,type="request") => step(a,b,label,detail || nodes[b].detail,type);
  const line = (label, ids, labels=[], type="request") => flow(label,ids,ids.slice(1).map((id,i)=>link(ids[i],id,labels[i] || "continua",null,type)));
  const chapters = [
    chapter("visao","Visão geral","Por onde passa um segmento?","Escolha uma rota. Os dois Edges armazenam mídia independentemente; o navegador fala com o servidor selecionado.",[
      overview("Origin direto",[link("client","origin","HTTPS · :443", "O navegador solicita HLS diretamente ao Origin da VPS.")],["origin","client"]),
      overview("Edge 01",[edgeRequest("edge1"),originRequest("edge1")],["origin","edge1","client"]),
      overview("Edge 02",[edgeRequest("edge2"),originRequest("edge2")],["origin","edge2","client"]),
      overview("Cache HIT",[step("edge1","client","HTTP · HIT","O Edge 01 atende pelo próprio cache neste exemplo.","response")],["edge1","client"]),
      overview("Cache MISS",[edgeRequest("edge1"),originRequest("edge1")],["origin","edge1","client"]),
      line("Plano de controle",["client","portal","runner"],["HTTP · JSON","Arquivos JSON"],"control"),
    ],{related:["http","implantacao"]}),
    chapter("origin","Origin remoto","O que roda na VPS?","O host Debian executa o proxy de entrada. Os serviços Docker geram e servem arquivos por interfaces distintas.",[
      line("Entrega pública",["client","proxy","origin","media"],["HTTPS :443","HTTP :8080","leitura"],"request"),
      line("Publicação administrativa",["operator","proxy","manager","ffmpeg"],["HTTPS :443","HTTP :8083","processo filho"],"control"),
      flow("Persistência",["sqlite","manager","media"],[link("manager","sqlite","SQLite · /state",null,"dependency"),link("manager","media","arquivos · /media",null,"dependency")]),
      flow("Implantação na VPS",["host","proxy","origin","manager"],[],[{title:"Debian · Nginx do host e Docker Engine",from:0,to:3,kind:"infra"},{title:"Docker · bridge padrão do Compose",from:2,to:3,kind:"infra"}]),
    ],{interfaces:[
      ["Nginx do host","Origin Nginx","HTTP","8080 → 80","/videos/…","Leitura HLS"],
      ["Nginx do host","Media Manager","HTTP","8083 → 8000","/api/v1/catalog[/{id}]","Consulta pública"],
      ["Admin via proxy","Media Manager","HTTPS → HTTP","443 → 8083","POST /api/media","Upload autenticado"],
    ],related:["publicacao","arquivos"]}),
    chapter("publicacao","Publicação de mídia","Como um upload vira uma publicação HLS?","A publicação é assíncrona. Explore a sequência, o fluxo de atividades e os estados persistidos no SQLite.",[
      seq("Sequência UML",["operator","manager","ffmpeg","sqlite","media","origin"],upload),
      view("Atividades","activity",{steps:upload}),
      flow("Estados da mídia",["received","waiting","processing","publishing","published","failed","removing"],[
        link("received","waiting","upload aceito",null,"control"),link("waiting","processing","reserva do job",null,"control"),
        link("processing","publishing","saída válida",null,"control"),link("publishing","published","confirmação",null,"control"),
        link("processing","failed","erro",null,"failure"),link("published","removing","solicitação",null,"control"),
        link("failed","removing","solicitação",null,"control"),
      ]),
    ],{related:["arquivos","origin"]}),
    chapter("arquivos","Anatomia dos arquivos","Como as listas HLS apontam para a mídia?","Explore uma publicação adaptativa representativa. Nomes e disposição seguem o código; valores de bitrate e duração são exemplos didáticos.",[
      view("Explorador HLS","tree",{tree:"media"}),view("Linha do tempo HLS","tracks",{adaptive:false}),
      flow("Organização do cache",["variant","lookup","cache"],[
        link("variant","lookup","GET → chave"),link("lookup","cache","hash → arquivo",null,"dependency"),
      ]),
    ],{related:["bordas","abr"]}),
    chapter("bordas","Nós de borda","O que o Nginx faz entre o navegador e o Origin?","Cada Edge executa seu próprio Nginx. Explore as regras de proxy, a entrada persistida e os estados visíveis na resposta.",[
      flow("Dois Edges",["edge1","edge2"],[]),
      line("Dentro do Edge",["ingress","edge1","lookup","cache"],["HTTP :80","chave e frescor","arquivo hash"]),
      seq("Do cache ao upstream",["origin","edge1","client"],http[2].steps),
    ],{facts:[
      ["Frescor e revalidação","O Edge usa as regras HTTP do upstream, incluindo Cache-Control e max-age; no Origin o TTL é definido por ORIGIN_MAX_AGE. proxy_cache_revalidate permite revalidar objetos expirados. proxy_cache_lock coordena o preenchimento concorrente da mesma chave."],
      ["Estados","HIT atende do cache; MISS consulta o upstream; REVALIDATED reutiliza após revalidação. DISABLED identifica cache desligado; BYPASS indica desvio por regra, como Range ou condições HTTP explícitas no pedido."],
      ["Cabeçalhos e cache downstream","X-Edge-ID identifica o Edge; X-Request-ID correlaciona a resposta; X-Cache-Status informa o estado. O modo Experimental governa o cache HTTP do navegador e preserva o proxy_cache."],
    ],related:["http","arquivos"]}),
    chapter("http","Distribuição HTTP","Qual requisição sai de onde?","Percorra os pedidos e as respostas. Origin, Edge 01 e cliente ocupam as mesmas posições em todos os cenários.",http,{related:["bordas","cliente"]}),
    chapter("cliente","Cliente e reprodução HLS","O que acontece entre o Play e o primeiro quadro?","O navegador carrega mídia, enfileira amostras, decodifica e apresenta quadros. Selecione uma etapa para ver o papel de cada componente.",[
      view("Do Play ao quadro","activity",{steps:[
        step("client","source","Inicia e identifica a fonte","O operador escolhe mídia e origem manual ou solicita uma rota automática."),
        step("source","manifest","Baixa a lista mestre","HLS.js lista qualidades em HLS adaptativo; no modo fixo, pode usar a playlist da representação."),
        step("hls","variant","Carrega a playlist de representação","A lista de mídia resolve URIs e durações dos segmentos."),
        step("hls","hls","Solicita os segmentos","As requisições saem do navegador ao servidor selecionado.", "request", "GET …/segment00000.ts"),
        step("hls","buffer","Alimenta o buffer MSE","HLS.js prepara as amostras e as acrescenta ao SourceBuffer."),
        step("buffer","video","Decodifica e apresenta","O navegador consome amostras no ritmo da mídia e apresenta os quadros."),
      ]}),
      view("Sequência dos objetos","sequence",{ids:["origin","edge1","client"],steps:[
        step("client","edge1","GET master.m3u8","Lista as alternativas anunciadas."),step("edge1","client","200 · lista mestre","O player descobre as variantes.","response"),
        step("client","edge1","GET 720p/index.m3u8","Abre a lista de segmentos da representação."),step("edge1","client","200 · lista de mídia","Recebe durações e URIs relativas.","response"),
        get("edge1","GET segmento inicial"),edgeBody("HIT","Neste exemplo, o segmento veio do cache do Edge."),
      ]}),
      view("Evolução conceitual do buffer","tracks",{adaptive:true,bufferOnly:true}),
    ],{related:["arquivos","abr"]}),
    chapter("abr","Streaming adaptativo","Como o player escolhe a representação?","O ABR escolhe a qualidade. O Controller escolhe o servidor. A visualização usa dados didáticos e não replica o algoritmo do HLS.js.",[
      view("Qualidades e buffer","tracks",{adaptive:true}),
    ],{related:["cliente","controller"]}),
    chapter("portal","Portal e código","Onde cada parte do portal executa?","A interface e o player executam no navegador. Controller e API do laboratório pertencem ao FastAPI. A orquestração roda fora do contêiner do portal.",[
      line("Frontend e backend",["hls","client","portal","controller"],["módulo JS","HTTP :8090","chamada Python"],"control"),
      line("Backend e Runner",["portal","workspace","runner"],["grava comando","lê comando"],"control"),
      line("Recibos e estado",["runner","workspace","portal"],["publica JSON","consulta JSON"],"control"),
      view("Explorador do repositório","tree",{tree:"repo"}),
    ],{related:["controller","runner"]}),
    chapter("controller","Seleção de servidores","Como uma sessão automática recebe um Edge?","A decisão usa candidatos elegíveis e métricas observadas. As sondas distinguem saúde do processo, diagnóstico de entrega e latência da classe.",[
      view("Atividade de seleção","activity",{steps:[
        step("client","controller","Solicita a sessão","O cliente indica mídia, versão, qualidade e política.","control","POST /api/sessions"),
        step("controller","eligible","Verifica os candidatos","Filtra saúde, entrega, catálogo, destino permitido e vaga."),
        step("eligible","denied","Sem elegíveis → recusa","A reserva não é criada quando nenhum destino atende aos critérios.","failure"),
        step("eligible","policy","Com elegíveis → aplica a política","Usa sondas e observações comparáveis conforme a política."),
        step("policy","reservation","Reserva e retorna a rota","Decisão e reserva são atômicas no Controller. O corpo HLS sai do Edge."),
        step("client","reservation","Renova ou encerra a reserva","Heartbeat renova o TTL. Encerramento ou expiração liberam a sessão.","control","POST /api/sessions/{sid}/heartbeat · DELETE /api/sessions/{sid}"),
      ]}),
      view("Explorar políticas","policies",{}),
    ],{related:["failover","portal"]}),
    chapter("failover","Failover e recuperação","O que acontece se o Edge falhar?","A troca passa pelo navegador e pelo Controller. A afinidade dura até o encerramento, expiração ou reatribuição confirmada.",[
      seq("Alternativa elegível",["edge1","controller","edge2","client"],[
        step("client","edge1","Erro na entrega","O player percebe erro de mídia no Edge atual.","failure"),
        step("client","controller","Solicita reatribuição","O Controller avalia evidência e elegibilidade de outro Edge.","control","POST /api/sessions/{sid}/reassign"),
        step("controller","client","Confirma Edge 02","O player conserva publicação e registra a posição a retomar.","response"),
        step("client","edge2","Carrega HLS no Edge 02","Reconstrói a reprodução e tenta a retomada. A evidência inclui segmentos na nova rota e avanço real do vídeo.","request"),
      ]),
      seq("Recusa da reatribuição",["edge1","controller","edge2","client"],[
        step("client","edge1","Erro na entrega","A falha de uma transferência é observada no consumidor.","failure"),
        step("client","controller","Solicita reatribuição","Uma sessão só pode ser reatribuída no fluxo limitado previsto.","control","POST /api/sessions/{sid}/reassign"),
        step("controller","client","Reatribuição recusada","Pode faltar confirmação de falha, alternativa elegível ou sessão válida. O Controller não envia vídeo e não migra a sessão por melhoria de custo.","failure"),
      ]),
    ],{related:["controller","cliente"]}),
    chapter("runner","Runner, clientes e NetEm","Onde se orquestra o tráfego e onde a fila atua?","O Runner opera do Debian WSL2. A atuação do NetEm ocorre no kernel local e o acesso externo segue as condições naturais da Internet.",[
      seq("Comando e recibo",["client","portal","workspace","runner"],[
        step("client","portal","POST /api/lab/commands","A página envia apenas operações tipadas no contrato.","control"),
        step("portal","workspace","Grava comando JSON","Valida origem, formato, limites e operação permitida.","control"),
        step("portal","client","202 · identificador do recibo","Aceita a solicitação; a aplicação ainda é assíncrona.","response"),
        step("runner","workspace","Lê e confirma a operação","Orquestra serviços e publica estado e recibo.","control"),
        step("client","portal","GET /api/lab/receipts/{id}","A interface acompanha o recibo publicado.","control"),
      ]),
      flow("Fila compartilhada",["client","generator","netem","edge1"],[
        link("client","netem","HTTP · entrada TCP",null,"request"),
        link("generator","netem","HTTP na bridge",null,"request"),
        link("netem","edge1","requisição ao Edge","Os consumidores compartilham o limite agregado quando os fluxos correspondem à mesma classe. Use a vista de entrega para seguir a resposta no sentido reverso.","control"),
      ]),
      flow("Entrega na fila",["client","generator","netem","edge1"],[
        link("edge1","netem","egress do Edge","No sentido reverso, a saída do Edge é classificada pelo destino. A taxa é agregada na classe, com atraso, jitter e perda quando configurados.","response"),
        link("netem","client","HTTP · entrada TCP","A resposta do Edge passa pela fila antes de voltar pelo ingresso TCP ao navegador.","response"),
        link("netem","generator","HTTP na bridge","O gerador recebe segmentos pelo mesmo caminho tratado quando a regra inclui seu destino.","response"),
      ]),
      line("Saída WAN experimental",["edge1","gateway","origin"],["HTTP · bridge lab","HTTPS :443"],"request"),
    ],{facts:[
      ["Filas e classes","O Runner usa tc para configurar NetEm no namespace verificado. Sentido define o egress tratado; banda limita a classe, atraso e jitter mudam a temporização e perda configura descartes."],
      ["Trecho Edge–Origin","No experimento WAN, atua na perna local entre o Edge e o gateway. Na operação rápida, o caminho Cliente–Edge pode ser tratado sem interpor o gateway ao HTTPS normal."],
    ],related:["protocolos","implantacao"]}),
    chapter("protocolos","Protocolos e interfaces","O que cada camada transporta?","Siga um segmento desde as interfaces virtuais e o IP até TCP, TLS quando aplicado, HTTP e o objeto HLS.",[
      view("Encapsulamento","activity",{steps:[
        step("bridge","bridge","Ethernet virtual · IP","A bridge encaminha quadros entre interfaces virtuais. IP endereça e roteia entre hosts e sub-redes."),
        step("ingress","ingress","TCP","Fluxo confiável entre portas. A entrada TCP local encaminha a conexão sem interpretar a mídia."),
        step("edge1","proxy","DNS, TCP e TLS","DNS resolve o nome do upstream. TLS autentica o Origin e protege o HTTP remoto; SNI identifica o hostname."),
        step("client","edge1","HTTP · CORS","Métodos, cabeçalhos e corpos. CORS define o acesso do navegador a recursos de outra origem; não substitui autenticação."),
        step("origin","client","HLS sobre HTTP","M3U8 descreve duração e caminho de segmentos MPEG-TS. A CDN distribui objetos HTTP; HLS organiza a reprodução."),
        step("portal","workspace","API JSON e IPC por arquivos","Chamadas locais de controle usam HTTP/JSON. Portal e Runner trocam arquivos no workspace."),
        step("origin","media","Acesso ao sistema de arquivos","O Nginx resolve a URI permitida no volume e lê o objeto publicado."),
      ]}),
    ],{interfaces:[
      ["Navegador","Entrada TCP → Portal","HTTP","8090 → 8000","/ e /api/…","Interface e controle local"],
      ["Navegador","Entrada TCP → Edges","HTTP sobre TCP","47181/47182 → 80","GET /videos/…","Entrega HLS"],
      ["Navegador ou Edge","Proxy da VPS","HTTPS","443","GET /videos/…","Conteúdo remoto"],
      ["Navegador","Proxy da VPS → Manager","HTTPS → HTTP","443 → 8083 → 8000","GET /api/v1/catalog","Catálogo público"],
      ["Entrada TCP","Gateway WAN","HTTP","47080/47089 → 80","Entrega direta experimental / catálogo","Admissão local em WAN"],
      ["Gerador","Edges","HTTP","80 na bridge lab","GET /videos/…","Carga virtual"],
      ["Portal","Runner","Arquivos JSON","—","/experiment-inbox","Comando validado"],
      ["Nginx Origin","Volume media","Sistema de arquivos","—","/media/public/videos","Leitura de objetos"],
    ],related:["http","implantacao"]}),
    chapter("implantacao","Implantação completa","Quais fronteiras existem entre serviços e hosts?","A implantação detalhada fica dividida por finalidade. Selecione uma camada para ver seus nós e interfaces sem cruzar caminhos independentes.",[
      view("Sistema inteiro","system",{}),
      flow("Infraestrutura",["host","proxy","origin","manager","windows","client","runner","bridge"],[],[
        {title:"VPS remota · Debian",from:0,to:3,kind:"infra"},{title:"Docker Engine · contêineres da VPS",from:2,to:3,kind:"infra"},
        {title:"Estação local · Windows e Docker Desktop",from:4,to:7,kind:"infra"},{title:"Debian WSL2 · Runner e acesso ao Engine Linux",from:6,to:7,kind:"infra"},
      ]),
      line("Plano de dados",["origin","edge1","ingress","client"],["HTTPS :443","HTTP :80","HTTP :47181"],"response"),
      line("Plano de controle",["client","portal","workspace","runner"],["HTTP :8090","JSON em volume","arquivos"],"control"),
      flow("Armazenamento",["origin","media","manager","sqlite","edge1","cache","runner","workspace"],[
        link("origin","media","leitura",null,"dependency"),link("manager","media","escrita",null,"dependency"),
        link("manager","sqlite","estado",null,"dependency"),link("edge1","cache","cache próprio",null,"dependency"),link("runner","workspace","registros",null,"dependency"),
      ]),
      line("Comunicação externa",["origin","proxy","edge2"],["HTTP :8080","Internet · HTTPS :443"],"response"),
      flow("Comunicação interna",["ingress","edge1","edge2","generator","portal","gateway","netem","bridge"],[],[
        {title:"Docker Desktop · Engine Linux · bridge lab interna",from:0,to:7,kind:"infra"},
      ]),
    ],{facts:[
      ["Portas publicadas","O portal usa 127.0.0.1:8090; a entrada TCP oferece 47181/47182 para mídia dos Edges e 47080/47089 para caminhos experimentais. A VPS publica o proxy HTTPS em 443 e mantém os serviços internos em loopback."],
      ["Volumes e processos","Os Edges não compartilham cache. O Runner e o workspace ficam no Debian WSL2, fora do contêiner do portal. FFmpeg e ffprobe são processos filhos do Media Manager na VPS."],
    ],related:["origin","portal"]}),
  ];

  const file = (name, detail, content = "") => ({name,detail,content});
  const dir = (name, detail, children) => ({name,detail,children});
  const profiles = [["360p","640x360",760000],["480p","854x480",1330000],["720p","1280x720",2750000]];
  const master = ["#EXTM3U","#EXT-X-VERSION:6","#EXT-X-INDEPENDENT-SEGMENTS",...profiles.flatMap(([p,r,b])=>[
    `#EXT-X-STREAM-INF:BANDWIDTH=${b},AVERAGE-BANDWIDTH=${Math.round(b*.82)},RESOLUTION=${r},CODECS="avc1.64001f,mp4a.40.2"`, p+"/index.m3u8",
  ])].join("\n");
  const mediaPlaylist = "#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-TARGETDURATION:4\n#EXT-X-MEDIA-SEQUENCE:0\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXT-X-INDEPENDENT-SEGMENTS\n#EXTINF:4.000000,\nsegment00000.ts\n#EXTINF:4.000000,\nsegment00001.ts\n#EXTINF:4.000000,\nsegment00002.ts\n#EXTINF:4.000000,\nsegment00003.ts\n#EXT-X-ENDLIST";
  const trees = {
    media: [
      dir("/state","Volume catalog, privado ao Media Manager.",[
        dir("uploads","Área de entrada e temporários do upload.",[
          file("<id>.mp4","Fonte validada usada pelo job. A fila recupera fontes persistidas quando necessário."),
        ]),
        file("catalog.sqlite3","Estado, versão e metadados da publicação, lidos pelas APIs do Manager. O arquivo não é exposto pelo Origin."),
      ]),
      dir("/media","Volume media montado pelo Manager e pelo Origin.",[
        dir("staging","Área em que o worker gera e valida o HLS antes do rename.",[dir("<id>","Diretório temporário da saída HLS.",[file("master.m3u8","Gerado para a publicação adaptativa após validar as variantes.",master)])]),
        dir("public","Raiz de conteúdo do Nginx Origin.",[dir("videos","Prefixo público /videos/.",[
          dir("<id>","Identificador da mídia com 32 caracteres hexadecimais.",[dir("<versão>","Identificador da versão publicada com 32 caracteres hexadecimais.",[
            file("master.m3u8","Lista representações. BANDWIDTH e AVERAGE-BANDWIDTH indicam taxas anunciadas em bit/s; RESOLUTION indica o raster e CODECS identifica o áudio e o vídeo codificados. 720p/index.m3u8 é relativo a esta lista.",master),
            ...profiles.map(([p])=>dir(p,"Subdiretório da representação "+p+".",[
              file("index.m3u8","EXTINF indica a duração em segundos. Os segmentos abaixo são relativos a esta playlist.",mediaPlaylist),
              ...[0,1,2,3].map(i=>file("segment0000"+i+".ts","Segmento MPEG-TS com vídeo H.264 e, quando disponível, áudio AAC. A URL preserva ID, versão e representação.")),
            ])),
          ])]),
        ])]),
      ]),
    ],
    repo: [
      dir("origin/","Nginx do Origin remoto e contrato do catálogo público.",[file("nginx.conf",nodes.origin.detail),file("catalog-location.conf","Encaminhamento das consultas de catálogo pelo vhost HTTPS da VPS.")]),
      dir("media-manager/","Aplicação de publicação na VPS.",[dir("app/","Gerenciamento de mídia.",[
        file("main.py",nodes.manager.detail),file("uploads.py","Valida e grava o multipart enviado pelo administrador."),
        file("catalog.py",nodes.sqlite.detail),file("jobs.py","Worker, transições recuperáveis, rename de publicação e fila."),
        file("transcoder.py","Codificação HLS fixa, validação e execução de FFmpeg/ffprobe."),
        file("adaptive.py",nodes.ffmpeg.detail),file("public_catalog.py","Serializa publicações aptas na API pública."),
      ])]),
      dir("edges/","Imagem, entrada e configuração de cache dos Edges.",[file("nginx.conf.template",nodes.cache.detail)]),
      dir("portal/","FastAPI, HTML e módulos de navegador.",[
        file("app.py",nodes.portal.detail),file("index.html","Marcações do player, painéis e navegação da aplicação."),
        dir("controller/","API, monitoramento e políticas no backend do portal.",[file("core.py",nodes.controller.detail),file("policies.py",nodes.policy.detail),file("monitor.py","Sondas periódicas internas e estado de saúde.")]),
        dir("lab/","Contrato e interface do Runner.",[file("api.py",nodes.workspace.detail),file("contract.py","Valida cenários e comandos antes de gravá-los no workspace.")]),
        dir("static/","Scripts e estilos entregues ao navegador.",[file("portal.mjs",nodes.client.detail),file("session.mjs","Métricas, eventos, buffer e exportação."),file("lab.mjs","Comandos, recibos e acompanhamento do laboratório.")]),
      ]),
      dir("generator/","Gerador HTTP assíncrono e contratos de demanda.",[]),
      dir("scripts/","Operação e orquestração no Debian WSL2.",[
        file("platform.sh","Implementação compartilhada pelos atalhos start.sh e stop.sh."),
        file("experiment.py",nodes.runner.detail),file("experiment_docker.py","Valida a topologia e controla os serviços do laboratório."),
        file("experiment_network.py","Aplica e restaura perfis no ciclo de vida do Runner."),
        file("controller_ingress.py",nodes.ingress.detail),file("wan_gateway.py",nodes.gateway.detail),
        dir("netem/","Operações tipadas para perfis e filas.",[file("lab.py",nodes.netem.detail)]),
      ]),
      file("compose.yml","Serviços e volumes usados pelo Origin e pelo Media Manager na VPS."),
      file("compose.wan.yml","Overlay que restringe a saída experimental ao gateway."),
      file("compose.wan-normal.yml","Overlay de entrega cotidiana, com HTTPS direto dos Edges."),
      file("start.sh","Inicia a plataforma via scripts/platform.sh."),
      file("stop.sh","Cancela operações, restaura as filas e encerra os componentes locais."),
    ],
  };
  const policies = [
    ["Manual","Restringe o destino ao Edge solicitado; Origin direto usa seleção manual.","Com Edge 02 explícito, o candidato é Edge 02, se elegível."],
    ["Random","Gera índice a partir de hash da seed e ordinal sobre candidatos ordenados.","Com dois elegíveis, o destino depende da seed e da posição da decisão."],
    ["Round Robin","Alterna pelo cursor compartilhado entre os elegíveis e atualiza o cursor na reserva.","Fluxo conceitual: Edge 01 → Edge 02 → Edge 01."],
    ["Menor Latência","Compara medianas de sondas da mesma classe e tipo. Sem amostra comum, registra fallback para Round Robin.","Com sondas comparáveis de 40 ms e 15 ms, a opção é Edge 02."],
    ["Menor Carga","Compara sessões reservadas, iniciando, ativas e pausadas por capacidade configurada. No empate usa o cursor.","Com capacidades iguais e 4 sessões contra 1, a opção é Edge 02."],
    ["Adaptativa","Minimiza 0,40 L + 0,30 C + 0,20 T + 0,10 E. L é latência, C é carga, T é custo de vazão e E é erro. Dimensões indisponíveis são retiradas para todos e os pesos restantes renormalizados.","Um Edge com menor latência pode perder se a combinação de custos favorecer o outro."],
  ];
  return {nodes,chapters,trees,policies,profiles};
})();
