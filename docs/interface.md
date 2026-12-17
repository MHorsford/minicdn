# Interface da Mini-CDN 2.0

## Etapa 1 - Sistema de design e estrutura global

As matrizes relacionam os controles da interface ao código e às evidências de dezembro de 2026. A numeração identifica os conjuntos de capturas e verificações. Os exemplos com dados simulados documentam a apresentação visual.

### Linha de base

- A comparação visual tomou como referência os arquivos locais da revisão `448b65f` com as alterações do painel W2.
- O protótipo orientou a paleta, o contraste e o cabeçalho horizontal.
- O inventário original da Etapa 0 estava indisponível. A matriz suplementar usa o [HTML](../portal/index.html), o [módulo do portal](../portal/static/portal.mjs), o [laboratório](../portal/static/lab.mjs) e o [manual](manual-operacional.md).

### Arquivos de implementação

| Arquivo | Alteração |
|---|---|
| [portal/index.html](../portal/index.html) | Cabeçalho horizontal responsivo, seis destinos, ações operacionais discretas e link para saltar ao conteúdo. |
| [portal/static/portal.css](../portal/static/portal.css) | Tokens em `:root`, fontes locais ou de sistema, métricas e logs em monoespaçada, superfícies, controles, gráficos, estados e foco. |
| [portal/static/portal.mjs](../portal/static/portal.mjs) | `navigate()` mantém os hashes, sinaliza o destino corrente e posiciona Laboratório e Clientes. `renderCatalogStatus()` apresenta carregamento, catálogo vazio e erro a partir do estado existente. O atalho de conteúdo preserva o hash. |
| [portal/static/quick-controls.css](../portal/static/quick-controls.css) | Os controles reais do Teste rápido usam as cores e os padrões compartilhados de campo, seleção, foco e métricas. |
| [portal/static/architecture.css](../portal/static/architecture.css) | Ferramentas, tabelas e superfícies aproveitam os tokens comuns. O conteúdo e o significado visual dos diagramas continuam nos arquivos existentes. |

A navegação identifica destinos por texto. As ações e o player reutilizam os ícones existentes. A base compartilhada define estilos para diálogos e menus quando esses elementos ou papéis estiverem presentes. As interações de tooltip e ampliação vêm dos componentes existentes.

### Matriz de correspondência da Etapa 1

| Capacidade | Destino e vínculo real | Cobertura no protótipo | Conferência de preservação |
|---|---|---|---|
| Catálogo, publicação selecionada, fonte, modo de reprodução, ABR e qualidade manual | Início (`#streaming`), `#asset`, `#source`, `#playback-mode`, `#quality`, `#policy` e `#video`. | Conceitual, com mídia fictícia. | Mesmos controles, elemento de vídeo e sessão. `refreshCatalog()` ganhou a atualização visual de status. |
| Sessão, servidor atual, séries, eventos, histórico HTTP e exportação JSON | Início, métricas ao lado do player, séries e histórico. `session.mjs` e `charts.mjs`. | Ilustrativa. | DOM operacional, coleta, filtros e exportação preservados pela comparação de código. |
| Teste rápido, NetEm, restauração, política de rota, cache, failover e concorrência | Início, ao lado do vídeo. `#quick-controls`, `#quick-context`, `#quick-consent`, `lab.mjs` e `quick-controls.js`. | Parcial. Controles reais de clientes e concorrência ausentes no exemplo. | Mesma montagem, eventos, confirmações e parâmetros. A integração visual alcança os campos e indicadores existentes. |
| Grupos, concorrência, distribuição e cancelamento | Clientes (`#clientes`), com os grupos e a operação do painel existente. | Gestão real de grupos ausente. | Agora tem atalho direto. `openQuick("advanced")` continua abrindo o painel compartilhado. |
| Roteiros, execução, rede e telemetria de rodada | Laboratório (`#laboratorio`), `lab.mjs`, `lab-guides.mjs`, `lab-live.mjs` e `/api/lab`. | Parcial. | Mantém formulários, eventos e contratos locais. A navegação expõe a seção e rola até sua posição. |
| Avançado, W2 e Preparar aula | Ações no cabeçalho. `#advanced-nav`, `#prepare-class`, `#advanced-drawer`, `#quick-prepared` e `#w2-lab`. | Preparação real ausente e W2 simplificada. | Mantém manipuladores, as nove opções W2 do checkout, disponibilidade por ambiente e consentimento. Pilotos locais em arquivos próprios mantêm seus pontos de entrada. |
| Infraestrutura, tráfego e decisões de rota | Infraestrutura (`#infraestrutura`), `controller.mjs` e consultas do Controller. | Parcial. | Hash, cartões, trajetos e consultas existentes preservados. |
| Resultados e evidências | Resultados (`#resultados`), dados do Runner, arquivos e downloads existentes. | Parcial. | Acesso direto, contratos e conteúdo preservados. |
| Arquitetura, diagramas, zoom, ampliação, inspeção e SVG | Arquitetura (`#arquitetura`) e [prévia estática](../portal/static/architecture-preview.html). | Diagramas simplificados. | Mesmos dados e scripts. A prévia reutiliza as cores e a tipografia compartilhadas. |
| Administração e publicação | Media Manager separado, pelo acesso já documentado. [Operação](manual-operacional.md) | Studio ilustrativo. | Upload, pipeline e catálogo administrativo mantêm os acessos existentes. As ações discretas no portal são do laboratório. |

### Uso e estudo

1. Início abre o Streaming. Laboratório leva aos roteiros e Clientes leva aos grupos. Avançado abre o painel completo. Preparar aula usa o fluxo existente de recortes.
2. `navigate()` seleciona áreas por hash. Os hashes do laboratório passam por `openQuick()`, que já torna o painel visível. A mudança marca o atalho corrente e rola até a seção correspondente.
3. `refreshCatalog()` consulta o catálogo. `renderCatalogStatus()` projeta o estado existente em texto e estilo, com `role="status"`. O símbolo `—` nas métricas mantém o significado de dado indisponível.
4. `portal.css` define a base. `quick-controls.css` e `architecture.css` reutilizam os tokens. A [prévia da Arquitetura](../portal/static/architecture-preview.html) pode ser aberta a partir do checkout com a infraestrutura desligada.

### Defesa e limites

- O que a validação da interface demonstra? Consistência dos componentes, foco, navegação e apresentação de estados no navegador isolado. Evidências de QoS, QoE e acerto de cache pertencem às campanhas e sessões de origem.
- **Por que o Teste rápido permanece perto do vídeo?** As ações pertencem ao contexto da sessão de reprodução. A etapa preservou os IDs, os manipuladores e as regras de autorização e restauração.
- **O que impede a navegação de iniciar uma campanha?** Os links alteram hash e visibilidade. Os comandos operacionais ficam ligados aos manipuladores das respectivas ações. O verificador isolado identifica pedidos de mutação e de mídia.
- A proposta dos seminários e os capítulos de multimídia, arquitetura e rede em `references/` foram consultados por extração de texto local via `pdftotext`. O registro desta etapa é de apresentação e usabilidade.

### Verificações

Passaram 15 testes unitários locais, a checagem de 15 scripts e módulos, a comparação dos 219 IDs originais do portal e a conferência de 229 arquivos externos ao diff de implementação. O Chrome isolado confirmou a navegação, o foco, os estados do catálogo, a prévia da Arquitetura, as nove condições W2 em perfil interceptado e a apresentação de Início nas seis larguras avaliadas.

A comparação com os artefatos originais da Etapa 0 ficou NÃO EXECUTADA. Reprodução com mídia, campanhas, rede, mutações de cache, publicação e validação remota também ficaram NÃO EXECUTADAS, conforme as restrições de escopo. [Matriz de validação](validation.md#minicdn-20---etapa-1) · [Evidências locais](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261212-minicdn20-etapa1/)

## Etapa 2 - Página inicial e catálogo de streaming

A verificação de 12/12/2026 incluiu inspeção estática, testes unitários e Chrome isolado.

### O que foi entregue

- Início abre uma vitrine com destaque manual, biblioteca de capas horizontais, pesquisa local por título e detalhes em diálogo nativo. O título do destaque, a duração e as qualidades vêm do snapshot publicado. A biblioteca distingue catálogo vazio, carregamento, falha com snapshot anterior e pesquisa sem resultado.
- Assistir agora e o botão de cada capa selecionam a publicação no seletor real e abrem o player. O operador confere fonte, modo e qualidade e usa Iniciar sessão. Player e controles abre a interface técnica mesmo com o catálogo vazio. Se houver sessão ativa ou em admissão, o caminho abre o player sem trocar a seleção daquela sessão.
- Capas gráficas foram desenhadas em CSS sobre a paleta da Etapa 1. O modelo público `PublicMedia` não entrega poster, thumbnail ou descrição. Os detalhes mostram os campos declarados quando disponíveis. Duração-alvo do segmento é rotulada separadamente da duração do vídeo.
- A primeira publicação do snapshot abre em destaque. A navegação é manual e mantém a escolha enquanto o ID existir. A ordem da biblioteca é a ordem do catálogo e a busca ignora diferenças de acento e caixa. As miniaturas limitam o título a duas linhas. O destaque e os detalhes exibem o título integral.
- Continuar assistindo ficou adiado. O player segue com seu estado de sessão e o Runner com seus parâmetros de recorte e reprodução controlada.

### Matriz suplementar atualizada

| Capacidade | Localização na Etapa 2 | Integração e preservação |
|---|---|---|
| Publicações reais, paginação e lista anterior sob falha | Início, biblioteca, destaque e detalhes. Atualizar catálogo está disponível no catálogo e no player. | Ambas as superfícies usam o `refreshCatalog()` existente. A biblioteca recebe o snapshot completo após a última página de `GET /api/v1/catalog`. |
| Destaque manual, pesquisa por título e detalhes | Início. Botões de destaque, Pesquisar vídeos e Detalhes. | O módulo de vitrine usa os dados recebidos e o diálogo nativo restaura o foco. Nenhuma imagem ou metadado demonstrativo integra o portal. |
| Publicação selecionada, Edge ou Origin, modo de cache, qualidade e ABR | Início → Assistir agora → Streaming ou Player e controles (`#reproducao`). | `openPublication()` seleciona o ID em `#asset` e chama `qualitySelect()`. Fonte e modo são mantidos. As validações e a admissão continuam em `start()`, incluindo o Controller e o Runner. |
| Sessão direta acionada pelo DOM e início pelo botão do player | `#start` e `#play-overlay` continuam disponíveis no mesmo DOM. | `startFromControls()` revela o player quando um cliente automatizado inicia explicitamente a partir do catálogo. A lógica de `start()` e o loader real foram preservados. |
| Teste rápido, estatísticas, histórico, exportação JSON e servidor conectado | Player e controles e após Assistir agora, ao lado do vídeo e abaixo dele. | IDs, layout do player, controles, métricas, observação e exportação permanecem. O cabeçalho separa a biblioteca da operação técnica. |
| Clientes, Laboratório e concorrência | Clientes e Laboratório no cabeçalho. O player continua disponível no contexto técnico. | Mantidos os formulários, grupos, cancelamento, NetEm e controles auxiliares. Abertura do painel usa o mecanismo existente. |
| Avançado, Preparar aula, W2 e recortes verificados | Ações existentes do cabeçalho. Voltar ao player encerra a visualização do painel. | As duas ações passam a abrir o painel no fragmento do player. Mantidos os acessos a clientes, às condições W2, aos recortes e ao consentimento. |
| Infraestrutura, Resultados, Arquitetura e Media Manager | Mesmos acessos da Etapa 1, incluindo a prévia estática e o acesso administrativo separado. | A publicação permanece na API e no painel próprios. O catálogo indica publicação disponível no Origin. A observação de cache ou servidor continua ligada aos dados reais da sessão e do laboratório. |

A lista foi complementada com as rotas de retorno, o acionamento direto do player pela automação, as condições do Controller e do Runner antes da mídia e o snapshot retido sob falha. São dependências reais que o protótipo conceitual não representa integralmente.

### Arquivos

| Arquivo | Estado e responsabilidade |
|---|---|
| [portal/static/catalog.css](../portal/static/catalog.css) | Criado. Layout, capas, detalhes e responsividade da biblioteca sobre os tokens existentes. |
| [portal/static/catalog.mjs](../portal/static/catalog.mjs) | Criado. `mountCatalog()`, busca, duração, destaque e detalhes com DOM e foco. |
| [portal/index.html](../portal/index.html) | Modificado. Marcação da vitrine, diálogo e divisão visual entre biblioteca e player. |
| [portal/static/portal.mjs](../portal/static/portal.mjs) | Modificado. Liga o snapshot ao catálogo e os botões à seleção e à abertura do fluxo preexistente. |
| [portal/static/lab.mjs](../portal/static/lab.mjs) | Modificado. Mudanças nos destinos de Avançado, Preparar aula e retorno ao player. |
| [tests/portal-unit.mjs](../tests/portal-unit.mjs), [tests/portal-browser.cjs](../tests/portal-browser.cjs) | Modificados. Casos de busca e duração. A suíte integrada alcança o player pelo fragmento de reprodução ou pelo link em Início. |

| [Evidências locais](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261212-minicdn20-etapa2/) | Criadas as capturas de desktop, início e biblioteca no celular e diálogo, o registro sanitizado e o verificador isolado. |

### Avaliação sem infraestrutura

Abra as capturas de [desktop](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa2/inicio-desktop.png), [celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa2/inicio-mobile.png), [biblioteca no celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa2/biblioteca-mobile.png) e [detalhes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa2/detalhes-desktop.png). Os vídeos e dados mostrados nessas capturas são fixtures de validação servidas apenas ao navegador descartável.

No PowerShell, a partir da raiz do checkout, execute o verificador com Node.js 22 e o Chrome local. Ele gera as capturas na mesma pasta e encerra o perfil descartável. As respostas são interceptadas em domínios `.invalid`. O comando não inicia Docker, servidor HTTP do portal ou o ambiente experimental.

~~~powershell
node .\evidence\phase05\20261212-minicdn20-etapa2\validacao-visual.cjs
~~~

### Fluxo e defesa

1. O `getCatalog()` mantém a validação pública de mídia, versões e cursores. `refreshCatalog()` armazena o último snapshot completo e encaminha os mesmos itens ao laboratório, ao seletor do player e a `mountCatalog()`.
2. A pesquisa filtra títulos desse snapshot e o destaque só troca o item exibido. `showMetadata()` monta o detalhe com texto e campos presentes. Nenhum dos dois chama a rede.
3. `openPublication()` transfere o identificador para `#asset` e abre `#reproducao`. O operador revê a configuração. `start()` continua responsável por validar o plano, selecionar ou confirmar a rota e entregar ao player o caminho versionado.
4. **Por que abrir um título não informa se houve HIT?** A existência no catálogo indica publicação. O HIT depende da fonte, do objeto versionado e da resposta observada em uma operação de mídia.
5. Por que a prévia isolada não mede QoE? O verificador confirma seleção, apresentação, foco e fronteiras de requisições. Medir qualidade percebida e interrupções requer mídia reproduzida e uma sessão nas condições experimentais documentadas. O Tema 11 foi conferido no PDF local da disciplina via `pdftotext`.

Passaram 17 testes unitários e a verificação do navegador em seis larguras de 320 a 1440 px. A seleção manual abriu apenas o manifesto esperado após início explícito, e a automática enviou ao Controller interceptado o ID, a versão, a qualidade e a política. Nenhum segmento foi solicitado. Reprodução efetiva, campanhas, concorrência, operações de cache, NetEm, publicação e VPS ficaram NÃO EXECUTADAS no escopo desta etapa. [Resultados por gate](validation.md#minicdn-20---etapa-2)

## Etapa 3 - Reformulação do player

A avaliação do player em 12/12/2026 combinou inspeção estática, testes unitários e navegação em Chrome isolado.

### Como ficou

- O nome da publicação identifica o player. O vídeo fica centralizado e conserva sua proporção, inclusive em tela cheia. Na configuração inicial, os seletores reais aparecem ao lado do vídeo no desktop e em um painel acessível abaixo no celular.
- Configurações reúne publicação, fonte, modo, qualidade HLS selecionada e política de roteamento, quando aplicável. A seleção em Assistir agora continua retornando ao player para revisão e início explícito. A sessão ativa preserva os bloqueios preexistentes.
- A sobreposição de transporte tem pausa, retomada, posição, duração, intervalos de buffer, silenciamento e volume. Recolhe após cerca de três segundos de inatividade enquanto o vídeo está tocando. Mouse, toque e teclado restauram a barra. Foco de teclado, pausa, busca e buffering mantêm a barra acessível. Controles do navegador dá acesso à interface nativa quando compatível com o estado da sessão.
- Teste rápido e Métricas abrem as seções existentes ao lado do vídeo e podem permanecer abertas juntas. O servidor aplicado e o estado da sessão ficam visíveis abaixo do vídeo. Séries, histórico de requisições e exportação mantêm seu local. O atalho em Métricas leva às séries no mesmo fragmento.
- A tela cheia padrão usa o contêiner do player, com vídeo, controles e painéis técnicos. Se o navegador oferecer apenas tela cheia nativa do vídeo, a alternativa é usada quando disponível e fora da W2. Esse modo tem as limitações próprias dos controles nativos e pode excluir os painéis HTML. Safari móvel e outras implementações nativas não foram ensaiados nesta etapa. [Fullscreen API](https://developer.mozilla.org/en-US/docs/Web/API/Fullscreen_API) · [Vídeo no Safari](https://developer.apple.com/documentation/webkit/delivering-video-content-for-safari)

### Levantamento e matriz suplementar

| Capacidade real | Origem e relação com a sessão | Local na Etapa 3 |
|---|---|---|
| Vídeo, HLS e início explícito | Um `#video`, com `playsinline` e `preload="none"`. O Dockerfile continua fixando HLS.js em 1.7.4. `start()` verifica os pré-requisitos e `startPlayer()` monta HLS, loader, eventos e observação. | Quadro central. `#start` e `#play-overlay` mantêm os pontos de entrada. |
| Pausa, retomada e encerramento | `video.pause()` e `video.play()` produzem os eventos de mídia já observados. `finish()` encerra a sessão, chama `teardown()` e libera a rota quando aplicável. | Pausa e retomada na sobreposição. Encerrar sessão permanece uma ação separada abaixo do vídeo. |
| Fonte, modo normal ou experimental, seleção manual e automática | Valores vêm de `/config.json`, `#source`, `#playback-mode` e `#policy`. `start()` confere a permissão da rodada, política de cache e rota do Controller quando aplicável. | Painel Configurações com os seletores originais. O servidor aplicado e o motivo permanecem no resumo ativo. |
| ABR e qualidade manual | `qualitySelect()` publica as variantes reais. `applyQuality()` mantém o algoritmo e a escolha de nível. Os eventos mantêm qualidade solicitada, baixada e efetivamente apresentada. | `#quality` é o seletor original em Configurações. Métricas mantém a distinção entre qualidade solicitada, baixada e reproduzida. |
| Failover e troca explícita para Edge 01 | `failover()` usa decisão, verificação de destino e reatribuição do Controller. `quick-use-edge` é outro fluxo e explicitamente encerra e inicia a sessão para a fonte escolhida. | Estado da sessão, servidor atual e reatribuição no resumo abaixo do vídeo. A ação rápida de Edge continua no painel existente. |
| W2, recorte e restrições | A admissão real do Runner, o relógio iniciado por `playing`, a desativação de `video.controls` e as regras para pausa e busca foram preservados. | A superfície também bloqueia a barra manual e a alternativa nativa sob W2. Permanece a ação Encerrar sessão. |
| Teste rápido, clientes e concorrência | `setQuickPlayback()` vincula a sessão à fonte e às ações dependentes do enlace. `syncQuick()` usa o vídeo e os dados do Runner para contagem de cliente real e virtual. Comandos, consentimentos e confirmações vêm do painel real. | Teste rápido no contêiner do vídeo, com `#quick-controls`, `#quick-context` e `#quick-consent`. Clientes e Laboratório mantêm os acessos complementares do cabeçalho. |
| Estatísticas, log HTTP e exportação | Eventos, callback de quadros, amostras de sessão e telemetria do Controller continuam em `portal.mjs`, `session.mjs` e módulos existentes. O poll de amostras permanece em 120 ms e o heartbeat segue o intervalo da rota. | Métricas mostra os valores de sempre. Ver séries e histórico leva ao acompanhamento completo e ao JSON. |
| Navegação, preparo e catálogo | `#streaming`, `#reproducao`, a pesquisa e os detalhes mantêm as rotas das Etapas 1 e 2. O cabeçalho conserva Avançado e Preparar aula. | Voltar à biblioteca mantém a política anterior de sessão. A navegação por fragmento pode fechar a tela cheia sem encerrar a sessão. |

Os exemplos demonstrativos do protótipo não representavam integralmente a admissão e as políticas de rota e cache, os bloqueios da W2, a troca explícita para Edge 01, a concorrência vinculada à sessão, os consentimentos e a exportação instrumental. A matriz registra onde cada vínculo real continua acessível.

### Arquivos

| Arquivo | Estado e responsabilidade |
|---|---|
| [portal/static/player.mjs](../portal/static/player.mjs) | Criado. `mountPlayer()` coordena apresentação, transporte HTMLMediaElement, painéis, foco e tela cheia. `bufferedSpans()` e `playerTime()` representam valores do vídeo. |
| [portal/static/player.css](../portal/static/player.css) | Criado. Composição do player, encaixe proporcional, sobreposição, painel e adaptações para tela cheia e telas pequenas. |
| [portal/index.html](../portal/index.html) | Modificado. Organiza os mesmos nós operacionais em palco, ações permanentes e painéis acessíveis. |
| [portal/static/portal.mjs](../portal/static/portal.mjs) | Modificado. Monta a superfície uma vez, comunica estado já existente, exibe a rota real no resumo e coordena a saída da apresentação em tela cheia. |
| [portal/static/portal.css](../portal/static/portal.css), [portal/static/interface-icons.mjs](../portal/static/interface-icons.mjs) | Modificados. Estilos específicos passam à folha do player. Os novos botões usam a iconografia compartilhada. |
| [tests/portal-unit.mjs](../tests/portal-unit.mjs) | Modificado. Casos dirigidos para tempo indisponível e representação de intervalos separados de buffer. |

| [Evidências locais](https://github.com/MHorsford/minicdn-full/tree/main/evidence/phase05/20261212-minicdn20-etapa3/) | Criados o verificador isolado, o registro sanitizado e as capturas de configuração, reprodução, tela cheia, pausa, buffering, erro, Teste rápido no celular e bloqueio W2. |

### Avaliar o player sem infraestrutura

- Configuração inicial em [desktop](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/configuracao-desktop.png) e [celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/configuracao-mobile.png).
- Reprodução simulada em [desktop](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/reproducao-desktop.png), [celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/reproducao-mobile.png) e [tela cheia com painéis abertos](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/tela-cheia-desktop.png).
- [Pausa](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/pausa-desktop.png), [buffering](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/buffering-desktop.png), [erro](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/erro-desktop.png), [Teste rápido no celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/teste-rapido-mobile.png) e [bloqueio W2](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa3/w2-desktop.png).

Na raiz do checkout, execute com Node.js 22 e o Chrome local. O verificador lê o mesmo HTML, CSS e módulos do portal. As respostas usam domínios `.invalid` e interceptação. A paisagem, as publicações de teste e os eventos simulados pertencem ao verificador. O procedimento gera as evidências em perfil descartável, com a infraestrutura desligada.

~~~powershell
node .\evidence\phase05\20261212-minicdn20-etapa3\validacao-visual.cjs
~~~

### Fluxo e defesa

1. A biblioteca seleciona `#asset`. A escolha de fonte, modo e variante continua em `updateForm()` e `qualitySelect()`.
2. Iniciar sessão aciona `start()`. Permissão, fonte, modo, política e criação de HLS seguem o caminho anterior. A camada visual recebe a projeção de estado em `playerUi.updateForm()`.
3. Eventos do elemento de vídeo atualizam a barra. Busca, volume e pausa só agem quando o operador usa seus controles. Painéis, inatividade e tela cheia apenas reorganizam a apresentação.
4. **Por que pausa e encerramento continuam separados?** A pausa registra a suspensão da reprodução na sessão existente. O encerramento destrói a instância HLS, libera a rota e conclui o registro de eventos.
5. O que significa a barra de buffer? Ela mostra os intervalos informados pelo navegador. A métrica de buffer contínuo é calculada separadamente para o ponto de reprodução. O material local de Fundamentos e Arquiteturas, pp. 19-21, foi consultado via `pdftotext` para o vínculo entre QoS e QoE.
6. O que a tela cheia comprova neste teste? O Chrome apresentou o contêiner real com vídeo e painéis. A validação confirma o comportamento visual e os vínculos com o player. Reprodução e efeitos de rede pertencem aos ensaios operacionais.

Passaram 19 testes unitários e as verificações isoladas em seis larguras, de 320 a 1440 px. A configuração, a reprodução simulada, abertura de áreas, navegação e tela cheia mantiveram o mesmo vídeo e a mesma instância HLS da sessão simulada. O navegador só emitiu pedidos de manifesto ao iniciar explicitamente e as respostas foram interceptadas. [Matriz de validação](validation.md#minicdn-20---etapa-3)

## Etapa 3.1 - Fidelidade visual e experiência cinematográfica

12/12/2026. A partir de Assistir agora ou Player e controles, o portal abre a reprodução dedicada. A navegação global volta a aparecer ao retornar à biblioteca e continua disponível no Laboratório, em Clientes e nos demais ambientes. Esta etapa usou a matriz suplementar, a documentação das Etapas 1 a 3 e a composição visual do protótipo, especialmente as barras superior e inferior e os painéis em lados opostos.

### Composição e decisões

- O quadro audiovisual ocupa a janela de reprodução. O vídeo único permanece centralizado com `object-fit: contain`. As áreas livres são pretas. O nome da publicação e o retorno à biblioteca ficam sobre o quadro com Teste rápido e Métricas.
- Progresso, buffer, pausa, retomada, som, volume e tempo ficam sobre o vídeo na parte inferior. Qualidade abre o seletor real, Configurações abre o painel da sessão e Tela cheia amplia o próprio palco. O botão de encerramento permanece independente dos comandos de reprodução.
- Os seletores reais de publicação, fonte, modo, política e qualidade estão no painel inicial sobre a superfície audiovisual. Iniciar sessão continua explícito. Catálogo, dentro de Configurações, expõe a atualização e o estado da lista sob demanda.
- Teste rápido ocupa a esquerda e Métricas a direita no desktop. As duas regiões têm rolagem própria e fechamento independente. No celular em retrato, o Teste rápido abre sobre a faixa inferior e as métricas sobre a superior. A altura da folha inferior foi limitada para manter a maior parte da imagem de teste visível. O foco e a rolagem das folhas ficam dentro do quadro.
- Ver séries e histórico usa a região de métricas para abrir os gráficos, filtros, logs e exportação. O painel rápido pode permanecer aberto. Os controles convencionais se recolhem por inatividade e os painéis abertos continuam visíveis. Estado rotineiro continua anunciado, enquanto avisos de preparação, erro, buffering e bloqueio W2 conservam apresentação visual.

### Matriz suplementar atualizada

| Função ou vínculo existente | Localização e comportamento na Etapa 3.1 |
|---|---|
| Catálogo, pesquisa e seleção | A biblioteca das Etapas 1 e 2 conserva seus nós e eventos. Assistir agora seleciona a publicação e abre `#reproducao`. Voltar à biblioteca conserva a sessão segundo as regras existentes. |
| Configuração, início e controles nativos | `#player-config` usa os mesmos seletores, bloqueios, botão `#start` e opção de controles nativos. `#play-overlay` continua disponível com o painel fechado. |
| Qualidade e ABR | O botão de qualidade mostra a seleção atual e leva ao próprio `#quality`. A mudança de nível usa os manipuladores originais. Métricas conserva a distinção entre qualidade solicitada, baixada e reproduzida. |
| Play, pausa, posição, buffer, volume e encerramento | Mantidos `#video`, a superfície de transporte e os manipuladores HTMLMediaElement da Etapa 3. `#stop` encerra pelo mecanismo original. A W2 continua bloqueando a barra manual e a alternativa nativa. |
| Seleção de Edge, Controller e failover | Fonte e política estão em Configurações. A fonte aplicada, a decisão e eventual reatribuição ficam nas Métricas. A troca explícita para Edge 01 continua no Teste rápido nas situações já previstas. |
| Teste rápido, clientes, restauração e autorizações | Os nós `#quick-controls`, `#quick-context` e `#quick-consent` permanecem montados na camada. Categorias, comandos, estados e respostas continuam em seus módulos originais. |
| Telemetria, séries, logs e exportação | Métricas e seu painel contextual de séries/histórico mantêm todos os IDs, dados, filtros e `#export`. O acesso é possível na tela cheia do contêiner. |
| Laboratório, Clientes, Avançado e Preparar aula | Mesmos atalhos e operações fora da reprodução dedicada. A visualização de apoio do vídeo permanece nesses contextos e o fechamento do painel Avançado devolve o player. |
| Infraestrutura, Resultados e Arquitetura | Navegação, telas e consulta de dados existentes permanecem acessíveis pelo cabeçalho fora do player dedicado. |

### Geometria e revisão visual

O verificador usou `getBoundingClientRect()` no `#video` e no `#player-screen` com coordenadas em pixels CSS. As 19 comparações registraram diferença zero em posição e dimensões antes e depois de abrir ou fechar os painéis comparados.

| Cenário | Antes, x, y e dimensões | Depois, x, y e dimensões |
|---|---|---|
| Desktop, Configurações, Métricas ou os dois painéis | 0, 0 · 1440 × 980 | 0, 0 · 1440 × 980 |
| Tela cheia, Teste rápido e Métricas | 0, 0 · 1440 × 980 | 0, 0 · 1440 × 980 |
| Tela cheia, séries, histórico e exportação | 0, 0 · 1440 × 980 | 0, 0 · 1440 × 980 |
| Celular em retrato, Teste rápido e depois os dois painéis | 0, 0 · 390 × 844 | 0, 0 · 390 × 844 |
| Celular menor, dois painéis | 0, 0 · 320 × 640 | 0, 0 · 320 × 640 |
| Paisagem, dois painéis | 0, 0 · 844 × 390 | 0, 0 · 844 × 390 |

A revisão das capturas verificou a transição do título e das barras, a ausência do cabeçalho administrativo e do botão de catálogo no quadro, a disposição simultânea dos painéis e o recorte visível da imagem de teste em retrato. Após um primeiro enquadramento móvel cobrir a imagem quase inteira, a folha inferior foi limitada e o verificador confirmou que pelo menos 70% da altura do quadro sintético 16:9 ficou acima dela em 390 × 844. Alterações da janela foram avaliadas em seis larguras entre 320 e 1440 px e em uma orientação paisagem adicional. [19 medições brutas](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/geometria.json)

### Capturas isoladas

| Estado | Captura |
|---|---|
| Configuração em desktop | [01 · Configuração desktop](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/01-configuracao-desktop.png) |
| Configuração em celular | [02 · Configuração mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/02-configuracao-mobile.png) |
| Reprodução com controles visíveis | [03 · Reprodução com controles](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/03-reproducao-controles-visiveis.png) |
| Reprodução com controles ocultos | [04 · Reprodução imersiva](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/04-reproducao-controles-ocultos.png) |
| Painel técnico aberto | [05 · Métricas](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/05-reproducao-painel-tecnico.png) |
| Teste rápido e Métricas juntos | [06 · Dois painéis](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/06-reproducao-dois-paineis.png) |
| Tela cheia sem painéis | [07 · Tela cheia](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/07-tela-cheia-sem-paineis.png) |
| Tela cheia com os dois painéis | [08 · Tela cheia e painéis](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/08-tela-cheia-dois-paineis.png) |
| Reprodução em celular | [09 · Reprodução mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/09-reproducao-mobile.png) |
| Teste rápido em celular | [10 · Teste rápido mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapa31/10-teste-rapido-mobile.png) |

### Arquivos e avaliação local

- `portal/index.html` organiza o vídeo, a barra e a camada de painéis no mesmo palco. `portal/static/player.css` define a tela dedicada e as posições e rolagens internas.
- `portal/static/player.mjs` controla abertura, foco e atualização do rótulo de qualidade. `portal/static/portal.mjs` marca o contexto dedicado. `portal/static/interface-icons.mjs` inclui retorno e encerramento.

Na raiz do checkout com Node.js 22 e Chrome local, o comando abaixo recria as capturas e as medições em perfil descartável. O catálogo, o estado da mídia e a imagem sintética são injetados só no verificador. As respostas e comandos previstos são interceptados e a infraestrutura permanece desligada.

~~~powershell
node .\evidence\phase05\20261212-minicdn20-etapa31\validacao-visual.cjs
~~~

### Fluxo, limites e defesa

1. `navigate()` identifica o fragmento de reprodução. A camada dedicada é aplicada quando o painel Avançado estiver fechado. O vídeo é dimensionado pelo palco e a camada `#player-dock` fica sobre ele.
2. `mountPlayer()` usa `showPane()` para alterar visibilidade e foco. Métricas e suas séries compartilham a região de acompanhamento. Teste rápido mantém fechamento independente.
3. Por que o vídeo mantém a geometria? Os painéis estão fora do fluxo que define largura e altura do palco. Alterações de mídia e eventos de sessão continuam nos manipuladores e no ciclo de vida testados na Etapa 3.
4. O que as capturas mostram sobre QoE? Mostram composição e acesso operacional em uma sessão simulada. Qualidade percebida e métricas de rede requerem medidas experimentais próprias. O material local de Fundamentos e Arquiteturas, pp. 19-21, foi consultado via `pdftotext`.

A tela cheia do contêiner foi confirmada no Chrome. O modo nativo de navegadores móveis pode mostrar somente o vídeo e seus próprios controles. Esse caminho e o comportamento em dispositivos físicos continuam sem verificação. [Fullscreen API](https://developer.mozilla.org/en-US/docs/Web/API/Fullscreen_API) · [Vídeo no Safari](https://developer.apple.com/documentation/webkit/delivering-video-content-for-safari)

Reprodução efetiva, concorrência, intervenções, cache e VPS ficaram fora da validação. [Gates da Etapa 3.1](validation.md#minicdn-20---etapa-31)

## Etapa 4 - Estatísticas para nerds

12/12/2026. O acesso no topo do vídeo abre as estatísticas à direita. A vista compacta usa rótulos e valores alinhados e numerais monoespaçados, com separadores discretos. As vistas Detalhado e Séries e histórico ficam na mesma janela. A leitura, os filtros e a exportação são possíveis na tela cheia do contêiner. O sinal `—` identifica valores indisponíveis.

### Matriz suplementar da Etapa 4

| Vínculo | Localização e dados preservados |
|---|---|
| Reprodução | Compacto expõe qualidade e resolução reproduzidas, buffer contínuo, interrupções, bitrate médio reproduzido, vazão medida no último segmento e trocas de qualidade. |
| Distribuição | Compacto inclui servidor atual e último estado de cache. Detalhado acrescenta política efetiva, decisão de rota e evento de failover, quando disponível. |
| Experiência | Detalhado inclui primeiro quadro, tempo e taxa de interrupção e erros de entrega. |
| ABR | Detalhado distingue qualidade solicitada, baixada e reproduzida. Estimativa do ABR permanece independente da vazão do segmento e do bitrate entregue ao vídeo. A capacidade configurada do enlace pertence ao Teste rápido. |
| QoS e QoE | O painel abre com TTFB e tempo total do último segmento recebido pela rede, throughput, cache hit ratio, tempo para iniciar e interrupções. Os valores em destaque têm fonte maior e usam a telemetria da sessão. |
| Acumulado | O cache hit ratio por requisições fica no topo de Compacto e Detalhado. O modo Detalhado acrescenta identificador da sessão, duração, HIT/MISS confirmados, byte hit ratio e totais por tipo de entrega. |
| Séries e histórico | Gráficos de buffer, vazão e bitrate no eixo comum, marcas de intervenções, eventos com filtro, requisições com filtro de entrega e exportação integral em JSON. Somente segmentos cruza o filtro de entrega com o tipo real do objeto e mostra a vazão de cada segmento quando medida. |

O protótipo mostrou a hierarquia em duas colunas, o seletor de vista e uma tabela ilustrativa de segmentos. A composição da MiniCDN usa as séries, a classificação de transporte, o registro de intervenções, a contabilidade de cache e a rota do código existente. A captura isolada da interface pode mostrar métricas indisponíveis conforme as evidências da própria fixture. [Validação da Etapa 4](validation.md#minicdn-20---etapa-4)

## Etapa 5 - Teste rápido flutuante

12/12/2026. A janela abre à esquerda. O seletor de categorias agrupa as dez opções do código em condições de rede, distribuição e entrega, e sessão de teste. Campos, valores numéricos, presets e ações ficam em uma única superfície. Trocar de categoria preserva o rascunho dos campos. A condição confirmada vem do último estado observado do executor no ciclo de atualização existente, com enlace, direção e parâmetros. A resposta do comando mantém mensagens de espera, confirmação, falha e restauração. Alterar um campo só edita o rascunho. Os botões de quantidade de clientes conservam a ação imediata prevista no fluxo anterior.

### Matriz suplementar da Etapa 5

| Categoria | Operações, parâmetros e estados preservados |
|---|---|
| Streaming adaptativo | Limitar ou liberar banda na entrega atual, presets, ajuste fino e restauração. Preserva a indicação de origem direta WAN e a troca explícita para Edge 01 nas condições já previstas. O ABR decide a qualidade. |
| Largura de banda | Escolher o enlace, ajustar a taxa ou liberar a fila e restaurar. Os destinos cliente-Edge, Edge-Origin e cliente-Origin continuam nas opções. |
| Latência | Enlace, atraso adicional por sentido, direção de ida/volta, entrega ou requisição e restauração. |
| Jitter | Enlace, atraso base, variação, presets e restauração. |
| Perda de pacotes | Enlace, porcentagem, presets e restauração. |
| Clientes virtuais | Quantidade, adição e remoção, destino, política automática inclusive aleatória, aplicação e restauração. Contadores de virtuais, player e total, distribuição por Edge, entregas HTTP e orçamento WAN permanecem. |
| Balanceamento | Política automática para novas sessões, Edge a degradar, atraso, aplicação e restauração. A reatribuição do player é observada nas estatísticas pelo mecanismo de failover existente. |
| Eficiência do cache | Escolha do Edge, solicitar e repetir o objeto na zona de teste, último cache e tempo, retorno de execução e interface de consentimento WAN já existente quando necessária. |
| Disponibilidade | Consulta de saúde de processo dos dois Edges e mensagens sem amostra. O diagnóstico de entrega segue na vista de infraestrutura. |
| Restaurar tudo | Restauração global pelos controles já existentes, encerramento dos clientes rápidos conforme o fluxo real e sessão audiovisual independente. |

Os exemplos do protótipo não tinham a abrangência dos enlaces, direções, intervenções finas, consumidores, orçamento e consentimento WAN nem os estados do executor. Os contratos do Runner, as validações de intervenção, os bloqueios W2 e as ações de cache e rede continuam nos seus caminhos existentes. O atalho contextual para Edge 01 e o nó de consentimento permaneceram na janela. [Validação da Etapa 5](validation.md#minicdn-20---etapa-5)

### Estrutura compartilhada

`#player-dock` continua sendo a referência espacial. `mountFloatingPanels()` prepara uma vez os dois painéis já montados. Em desktop com ponteiro preciso, arraste pela faixa do título e redimensione pelo canto inferior voltado para o centro do vídeo. Os dois pontos de ajuste também aceitam as setas e Shift aumenta o passo. As duas janelas iniciam fechadas em lados opostos. Cada cabeçalho conserva minimizar, expandir e fechar. O foco eleva a janela escolhida. Mover ou redimensionar atualiza somente as dimensões e a posição daquele painel, limitadas ao palco. Uma janela movida pode sobrepor a outra. Em retrato móvel, as folhas ficam nas regiões superior e inferior e a área interna rola. Navegar nas estatísticas ou manipular as janelas não aciona transporte, qualidade ou comandos no executor.

Do protótipo, foram reaproveitadas as proporções de uma janela estreita junto ao vídeo, os cabeçalhos baixos, a disposição oposta e a translucidez. Os modos e a navegação por rótulos foram desenhados para os dados reais, com corpos sem cartões aninhados. O enquadramento e a tipografia também foram conferidos em 1280, 1440 e 1920 px a 100%.

| Arquivos de interface | Responsabilidade |
|---|---|
| `portal/index.html`, `portal/static/interface-icons.mjs` | Cabeçalhos, garras, vistas das estatísticas e ícones. |
| `portal/static/floating-panels.css`, `portal/static/floating-panels.mjs` | Camada compartilhada, limites, arraste, teclado, redimensionamento, minimização e rolagem. |
| `portal/static/player.css`, `portal/static/player.mjs` | Integração com o palco, controle de abertura e seleção das vistas. |
| `portal/static/portal.mjs` | Filtro de objetos do histórico sobre o campo `kind` já registrado. |
| `portal/static/quick-controls.css`, `portal/static/quick-controls.js`, `portal/static/lab.mjs` | Seletor textual, edição e apresentação da condição confirmada. |

### Invariância da superfície audiovisual

Foram comparados os retângulos de `#video` e `#player-screen` em pixels CSS. As 21 comparações registraram diferença zero em posição e tamanho. A origem dos exemplos permaneceu em x = 0 e y = 0.

| Cenário | Antes | Depois |
|---|---:|---:|
| Desktop, mover ou redimensionar as duas janelas | 1440 × 980 px | 1440 × 980 px |
| Tela cheia, ambas as janelas e troca para histórico | 1440 × 980 px | 1440 × 980 px |
| Celular em retrato, duas janelas | 390 × 844 px | 390 × 844 px |
| Celular em paisagem, duas janelas | 844 × 390 px | 844 × 390 px |
| Desktop amplo, duas janelas | 1920 × 1080 px | 1920 × 1080 px |

### Galeria das Etapas 4 e 5

| Estado | Evidência isolada |
|---|---|
| Player sem painéis | [01 · Player](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/01-player-sem-paineis.png) |
| Estatísticas compactas | [02 · Compacto](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/02-estatisticas-compactas.png) |
| Estatísticas detalhadas | [03 · Detalhado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/03-estatisticas-detalhadas.png) |
| Séries e histórico | [04 · Séries](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/04-series-e-historico.png), [filtros e exportação](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-historico-e-exportacao.png) |
| Teste rápido | [05 · Streaming adaptativo](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/05-teste-rapido.png) |
| Categorias reais | [06 · Jitter](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/06-categorias-teste-rapido.png), [valor editado e condição confirmada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-rascunho-e-condicao-confirmada.png) |
| Dois painéis | [07 · Posições iniciais](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/07-ambos-os-paineis.png) |
| Minimização | [08 · Cabeçalhos recolhidos](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/08-paineis-minimizados.png) |
| Movimento e tamanho | [09 · Janelas ajustadas](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/09-paineis-movimentados-e-redimensionados.png) |
| Tela cheia | [10 · Dois painéis](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/10-tela-cheia-com-ambos.png) |
| Celular | [11 · Sobreposições no celular](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/11-mobile-com-os-dois-paineis.png), [rolagem interna](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-mobile-controles-de-rede.png) |
| Escala de desktop | [1280 px](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-desktop-1280.png), [1440 px](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-desktop-1440.png), [1920 px](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/extra-desktop-1920.png) |

No PowerShell, a partir da raiz do checkout, execute `node .\evidence\phase05\20261212-minicdn20-etapas45\validacao-visual.cjs`. O verificador usa Chrome em perfil temporário, respostas interceptadas, proxy de bloqueio e quadro sintético. [Medições do vídeo](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/geometria.json) · [Comandos interceptados](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261212-minicdn20-etapas45/comandos-interceptados.json)

As capturas devem ser julgadas na resolução original. A experiência móvel foi emulada no Chrome. Tela cheia nativa em hardware móvel e intervenções reais estão fora desta validação. As áreas Laboratório, Clientes, Infraestrutura, Resultados e Studio permanecem com os fluxos anteriores.

## Etapa 5.1 - Refinamento estético da experiência de streaming

13/12/2026. A reformulação cobre a marca, o cabeçalho, a vitrine, o catálogo, o palco audiovisual, a configuração da sessão e as duas ferramentas flutuantes. As referências funcionais foram a matriz suplementar, o código local e os registros das Etapas 1 a 5. O planejamento original e as referências de streaming foram usados para composição.

### Diagnóstico visual e correções

O protótipo foi aberto no Chrome local com o HTML original interceptado e uma política que bloqueia conexões externas. Foram inspecionadas a capa integrada à página, a distribuição dos controles e os dois painéis sobre o vídeo no desktop e em retrato. [Protótipo aberto no Chrome, início](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/ref-01-prototipo-inicio.png) · [Player](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/ref-02-prototipo-player.png) · [Mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/ref-03-prototipo-mobile.png)

O portal anterior limitava o catálogo a 1.600 px, emoldurava o banner e colocava pesquisa, título e ações em linhas pouco relacionadas. A marca e as oito entradas da navegação ocupavam 181,4 px em retrato. A configuração central media 480 px de largura no desktop, com instrução separada. Os ícones de transporte mediam 19,2 px e o ciano era usado simultaneamente em ações, estados, cronologia e navegação. O compacto de Estatísticas já usava linhas técnicas. A intervenção anterior mostrava o conteúdo real em uma superfície de densidade e cor próprias.

A vitrine agora ocupa a largura útil do navegador. Título, metadata e ação principal seguem o mesmo alinhamento da biblioteca a aproximadamente 4% da borda em desktop. O destaque sem moldura usa uma forma abstrata com gradientes laterais e inferiores. A grade 16:9 cresce com a tela e mantém as dimensões quando há duas publicações. Títulos longos ainda ficam disponíveis por inteiro nos detalhes. O cabeçalho móvel reúne os oito acessos em uma única abertura por teclado ou toque. O refinamento após a primeira captura manteve as duas ações do destaque na mesma linha em 320 px e dedicou uma linha própria mais larga à pesquisa.

A configuração passou a usar uma área ampla alinhada à esquerda, com a publicação ocupando sua própria linha e os parâmetros de sessão agrupados abaixo. A instrução da transição do catálogo permanece dentro da configuração. O player usa gradientes mais longos, ícones maiores e contraste entre progresso, buffer e trecho ainda indisponível. Os dois painéis herdam a mesma borda, cabeçalho, transparência, foco e escala. O destaque semântico da condição confirmada do Teste rápido usa a cor de confirmação. Estatísticas continua com rótulos de 13-14 px e valores de 13 px monoespaçados. O contraste do estado ativo usa um traço ciano, e valores indisponíveis continuam identificados por **-**.

| Medida no Chrome a 100% | Antes | Depois |
|---|---:|---:|
| Largura útil da página inicial, em 1920 × 1080 | 1.600 px | 1.905 px |
| Largura útil da página inicial, em 2560 × 1440 | 1.600 px | 2.560 px |
| Altura do destaque, em 1920 × 1080 | 375 px | 561,6 px |
| Cabeçalho desktop, em 1920 × 1080 | 63,8 px | 68 px |
| Cabeçalho fechado, em 390 × 844 | 181,4 px | 58 px |
| Largura da configuração, em 1440 × 900 | 480 px | 795 px |
| Alvo Pausar e ícone, em 1440 × 900 | 41,2 / 19,2 px | 46 / 24 px |
| Estatísticas compactas, em 1440 × 900 | 360 px de largura | 345,6 px de largura |

A barra de rolagem do Chrome consumiu 15 px nos estados de desktop com conteúdo além da janela. A escala combina títulos cinematográficos de 40-64 px em desktop para títulos regulares, título da configuração até 32 px, título de seção de 24 px, texto corrente de 14-16 px e técnico de 12-14 px. A superfície principal usa `#080D14`, `#0F171E`, `#131F2A` e `#1B2836`. `#F5F7FA` e `#A5B0BE` sustentam a leitura, e `#00A8E1` aparece em seleção e progresso, com uma variante mais clara para foco. As cores semânticas anteriores foram mantidas. Espaços principais em 4, 8, 12, 16, 24, 32 e 48 px. Transições de 180 ms respeitam `prefers-reduced-motion`.

### Matriz suplementar da Etapa 5.1

| Funcionalidade | Apresentação e contrato preservado |
|---|---|
| Início, Laboratório, Clientes, Infraestrutura, Resultados e Arquitetura | Mesmos fragmentos e links. O menu móvel reutiliza os nós e preserva o foco ao sair por Escape. |
| Preparar aula e Avançado | Botões com os mesmos identificadores e manipuladores, no cabeçalho em desktop e no menu móvel. |
| Catálogo | Paginação, atualização, busca, destaque manual, dados reais, detalhes, duração disponível e estados vazio, indisponível e carregando. Nenhuma capa atribuída a uma publicação sem imagem. |
| Configuração da sessão | Publicação, fonte, modo, política, qualidade, controles nativos, mensagens, catálogo auxiliar e início explícito permanecem. |
| Transporte e sessão | Mesmo elemento de vídeo, instância HLS, seleção de Edge, failover, Controller, eventos e encerramento. |
| Estatísticas para nerds | Compacto, Detalhado, Séries e histórico, segmento, filtros, métricas e exportação JSON conforme a matriz da Etapa 4. |
| Teste rápido | Dez categorias, edição, presets, controles e confirmação da Etapa 5. Comandos pendentes continuam no executor. |
| Painéis e tela cheia | Abertura simultânea, movimento, redimensionamento, minimização e fechamento independentes. O contêiner de tela cheia inclui as sobreposições e a geometria do vídeo permanece invariável. |
| Laboratório, Clientes, Infraestrutura, Resultados e Avançado | Estrutura interna, Runner, campanhas, cache, concorrência, NetEm e bloqueios W2 protegidos. |

### Divergências intencionais e limites

A arte usa formas e cores abstratas. O contrato atual não oferece capas próprias das publicações. A grade mantém a largura das capas quando há poucos itens, e o destaque é manual com leitura de posição. Os seis destinos da MiniCDN e as duas ações operacionais permanecem na navegação. O palco conserva a janela inteira do player dedicado da Etapa 3.1. Os ícones oferecidos correspondem aos controles reais. A configuração contextual permanece por exigência das sessões. As estatísticas apresentam eventos e medidas da aplicação, com filtros e exportação, e o Teste rápido conserva as categorias reais. As imagens e os números de demonstração do protótipo aparecem somente nas capturas de referência.

Em retrato, a proporção do vídeo resulta em faixas de preenchimento. Com duas ferramentas abertas, as faixas superior e inferior preservam a leitura da parte central. Cada faixa tem rolagem interna. Na largura de 320 px, parte das linhas e ações precisa dessa rolagem. Em telas com ponteiro de toque, mover e redimensionar dão lugar às posições responsivas. A tela cheia nativa de outros navegadores e aparelhos físicos segue fora da verificação.

### Arquivos do portal

| Arquivos | Responsabilidade |
|---|---|
| `portal/index.html` | Cabeçalho adaptável e nova disposição dos controles de catálogo e da mensagem de configuração. |
| `portal/static/portal.css` e `interface-icons.mjs` | Identidade, escala, cores, superfícies, foco e iconografia. |
| `portal/static/app-navigation.mjs` e `portal.mjs` | Montagem da navegação recolhível e retorno de foco. |
| `portal/static/catalog.css` e `catalog.mjs` | Vitrine fluida, capas abstratas, estado vazio e organização da biblioteca. |
| `portal/static/player.css` | Proporções, controles, gradientes e configuração inicial. |
| `portal/static/floating-panels.css` e `quick-controls.css` | Tratamento visual das janelas compartilhadas e da edição de condições. |

### Capturas comparativas da Etapa 5.1

As duas colunas usam as mesmas publicações e o mesmo quadro sintético nos cenários de reprodução. Cada link abre o PNG em resolução integral.

| Estado | Antes | Depois |
|---|---|---|
| Página inicial, 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/01-inicio-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/01-inicio-1920.png) |
| Página inicial, 1440 × 900 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/02-inicio-1440.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/02-inicio-1440.png) |
| Biblioteca com duas publicações | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/03-biblioteca-poucas.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/03-biblioteca-poucas.png) |
| Biblioteca com oito publicações | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/04-biblioteca-varias.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/04-biblioteca-varias.png) |
| Configuração inicial | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/05-configuracao.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/05-configuracao.png) |
| Reprodução com controles | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/06-reproducao-controles.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/06-reproducao-controles.png) |
| Reprodução imersiva | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/07-reproducao-imersiva.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/07-reproducao-imersiva.png) |
| Estatísticas compactas | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/08-estatisticas-compactas.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/08-estatisticas-compactas.png) |
| Estatísticas detalhadas | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/09-estatisticas-detalhadas.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/09-estatisticas-detalhadas.png) |
| Teste rápido | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/10-teste-rapido.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/10-teste-rapido.png) |
| Dois painéis | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/11-ambos-paineis.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/11-ambos-paineis.png) |
| Tela cheia | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/12-tela-cheia.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/12-tela-cheia.png) |
| Página inicial móvel | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/13-inicio-mobile.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/13-inicio-mobile.png) |
| Player móvel | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/14-player-mobile.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/14-player-mobile.png) |
| Painéis móveis | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/15-paineis-mobile.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/15-paineis-mobile.png) |
| Página inicial, 1280 × 720 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/extra-inicio-1280.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-inicio-1280.png) |
| Página inicial, 2560 × 1440 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/extra-inicio-2560.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-inicio-2560.png) |
| Configuração móvel | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/extra-configuracao-mobile.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-configuracao-mobile.png) |
| Detalhes da publicação | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/extra-detalhes.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-detalhes.png) |
| Séries | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/extra-series.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-series.png) |

[Menu a 320 px](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/extra-menu-mobile.png) · [Dimensões antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/antes/dimensoes.json) · [Dimensões depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/dimensoes.json) · [Geometria do vídeo](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa51/depois/geometria.json) · [Registro de validação](validation.md#minicdn-20---etapa-51)

Para repetir a avaliação local em PowerShell na raiz do checkout, execute `node .\evidence\phase05\20261213-minicdn20-etapa51\comparativo.cjs depois`. O script usa um Chrome local e bloqueia tráfego externo. Use a coluna Antes para consultar a linha de base registrada durante a auditoria inicial.

## Etapa 6.0 - Auditoria dos ambientes técnicos

13/12/2026. O levantamento parte do checkout baseado em `448b65f` com alterações locais, da matriz suplementar existente, das capturas da Etapa 5.1 e do planejamento original. O protótipo original foi renderizado no Chrome local com conexões bloqueadas. Seu menu lateral orienta densidade e hierarquia. Os totais, estados e topologia da referência são didáticos. [Referência aberta no Chrome](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/referencia-prototipo-laboratorio.png)

### Por que Laboratório aparecia em Clientes

`initQuick()` movia `#laboratorio` e `#clientes` para `#advanced-drawer`. `navigate()` tratava os dois hashes como parte da área de Streaming, mantinha `#reproducao` visível, chamava `openQuick("advanced")` e rolava até o destino. Esse caminho exibia ambos os ambientes e o player de apoio. Em Clientes, o limite inferior da página deixava também visível parte do Laboratório. A captura reproduz o problema em 1440 × 900. A opção Preparar aula já escondia Clientes por meio de uma condição em `openQuick()`. [Laboratório antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/00-laboratorio-vazio.png) · [Clientes antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/00-clientes-e-fronteira.png)

### Matriz suplementar dos ambientes técnicos

| Funcionalidade | Localização atual na base | Localização para a interface técnica | Dependência e estado compartilhado | Risco de regressão | Presença no protótipo |
|---|---|---|---|---|---|
| Sete roteiros guiados | `#guide-cards`, `#guide-setup`, `lab-guides.mjs` e `renderGuide()` | Navegação lateral e configuração central do Laboratório | `currentGuide`, `guideValues`, catálogo e `unavailable()` | Trocar roteiro durante condição ativa ou perder exigências específicas | Tópicos correlatos, sem os roteiros reais |
| Eficiência do cache | `guidePlan("cache")`, condições A-D | Configuração central e observação da sessão | Origem, Edge sem cache, frio e aquecido, mídia fixa, medição HTTP e atribuição | Misturar HIT, MISS, resposta HTTP e consulta ao Origin | Cache e amostras fictícias |
| Latência e distância | Condições livre e atraso em ambos os sentidos | Roteiro dedicado, com enlace e estado inicial do cache | Cliente-Edge ou Edge-Origin, tratamento por sentido, Runner/NetEm | Confundir atraso local com distância geográfica | Campo ilustrativo de atraso |
| Banda e congestionamento | Tratamentos livre e limitado | Roteiro dedicado com banda agregada | Clientes da mesma fila de entrega, vazão e tempos | Tratar o limite da fila como vazão por consumidor | Campo ilustrativo de banda |
| Jitter e perda | Atraso constante, jitter ou perda | Campos condicionais preservados | Valores por fator, distribuição normal, validação do jitter e TTFB observado | Eliminar restrição ou misturar drops e falhas HTTP | Campos sem o plano real |
| Streaming adaptativo | Roteiro ABR, condição automática ou fixa, preparo e recorte | Roteiro dedicado, com vínculo ao player existente | Publicação adaptativa, cache verificado, barra de buffer, orçamento, estados e reserva do navegador | Iniciar o recorte ao selecionar roteiro ou confundir fase de preparo com reprodução | Player e exemplos, sem Runner |
| Balanceamento | Roteiro de grupos dirigidos e automáticos, leitura do Controller | Configuração central e acompanhamento de distribuição | Políticas reais, atraso condicional, dois grupos, Web/Runner e métricas por Edge | Perder consumidores dirigidos, mudar a política ou misturar observações | Edge e topologia de exemplo |
| Disponibilidade e failover | Guia observacional e `/api/edges` | Diagnóstico somente leitura e vínculo Infraestrutura | Estado do processo, entrega, decisões, último redirecionamento observado | Inventar falha automatizada ou repetir sondas | Estados fictícios de saúde |
| Personalizado | `#lab-advanced`, grupos, condições A-D/R, modos, seed e tetos | Configuração central recolhível e acesso no menu | `draft`, `imported`, `plannedNetwork`, validação de plano e arquivos JSON | Duplicar edição de grupos ou aceitar plano sem validação | Ausente como editor funcional |
| Tratamentos programados e ao vivo | `#lab-network-settings`, `#live-network-form`, `liveNetwork()` | Editor de condições e seção de execução | NetEm, perfil em edição, confirmação, baseline, demanda exploratória, proteção W2 | Aplicar ou restaurar via abertura visual ou mudar semântica direcional | Rascunho demonstrativo |
| Execução e cancelamento | `#lab-execution`, `showStages()`, `observeLive()`, `act()` | Região de acompanhamento no Laboratório | `platform.active`, `state`, `guideRun`, `actionInFlight`, recibos e eventos | Recomeçar rodada ao trocar de tela ou inventar porcentagem | Estado simulado, sem cancelamento real |
| Clientes virtuais e concorrência | `#clientes` e grupos ao vivo do Laboratório | Página de Clientes existente e controles contextuais do Laboratório | Mesmo catálogo, rascunho, ações `add-group`, `resize` e `stop-group`, destinos, políticas, chegadas e carga | Confundir player e consumidores, perder tetos ou duplicar ações | Ausente como gerenciador |
| Observação de infraestrutura | `#infraestrutura`, `renderDashboard()` e `drawConsumerPaths()` | Área existente, objeto de etapa posterior | Controller para processo e entrega, idade de amostra, Nginx, latência do navegador/gerador, TTFB, custos, conexões, cache, CPU e memória | Duplicar sondas, usar amostra fora da janela ou apresentar dado ausente como zero | Topologia e dados didáticos |
| Resultados e comparação | `#resultados`, `refreshHistory()` e `results()` | Área existente, objeto de etapa posterior | Histórico e arquivos Runner, classificação, rodadas válidas/parciais/falhas, QoE, latência, recursos, cache, offload e decisões | Comparar chaves incompatíveis, perder evidências ou ocultar falhas | Navegação ilustrativa sem critérios |
| Diagnósticos, logs e exportação | `#lab-timeline`, filtros e JSON no player, arquivos em Resultados | Histórico na execução e acessos originais | Eventos Runner, `DATA_FILES`, plano, CSV/JSON/JSONL, correlação streaming/HTTP e evidências | Alterar resultados ou perder falhas parciais | Logs de exemplo |
| Preparar aula, Avançado e W2 | `#advanced-drawer`, `openQuick()`, `#quick-prepared`, `#w2-lab`, `#lab-wan-consent` | Mesmo contexto do player, com uso dos controles originais | `quickKey`, recortes verificados, fluxo WAN com autorização e limites, guardas experimentais | Perder retorno, criar nó duplicado ou iniciar preparo implícito | Acesso genérico sem campanhas reais |
| Teste rápido e Streaming | `#player-quick`, `setQuickPlayback()`, `publishActivity()` e sessão HLS | Painéis e player anteriores | Sessão, fonte, recebimento de eventos de laboratório, cliente físico, permissões, restauração e evidências | Alterar Edge ou reiniciar sessão na troca de painel | Apresentação parcial |

### Contratos, eventos e fronteiras

- O Runner responde a `GET /api/lab`, `/api/lab/runs`, `/api/lab/runs/{id}` e aos arquivos sob `/files/{parte}/{arquivo}`. `POST /api/lab/scenario` valida planos e apoia revisão, importação e exportação. `POST /api/lab/commands` entrega comandos explícitos e `GET /api/lab/receipts/{id}` acompanha o recibo. O servidor mantém a máquina de estados e as permissões.
- O Controller fornece `GET /api/edges`. A infraestrutura mantém a sondagem do navegador e `/api/observations` no fluxo existente, com bloqueio de repetição enquanto há consulta pendente. A disponibilidade e o balanceamento consultam a mesma visão do Controller no fluxo do Laboratório. Origin e Edges continuam compondo o caminho de mídia, com DNS, cache e distribuição sob configuração operacional.
- `refreshLab()` roda no intervalo existente de 1.400 ms e na mudança de hash, com `refreshInFlight`. `refreshInfrastructure()` roda no intervalo existente de 2.000 ms e dispara somente na vista elegível. O catálogo tem sua atualização periódica, e os temporizadores e eventos HLS pertencem à sessão original. A movimentação de elementos permanece dentro do mesmo documento.
- `minicdn:quick-command` entra no executor de ações rápidas, `lab-activity` leva eventos para a telemetria do player, `lab-playback-ended` encerra a reprodução prevista e `lab-prepare-player` encaminha o recorte explícito. `wan-before-submit` protege a autorização da janela. Os handlers de formulário continuam nos nós originais, inclusive o consentimento compartilhado com Teste rápido.
- O Laboratório conduz configuração e execução. Clientes acompanha consumidores e mantém as ações que já possuía. Infraestrutura observa saúde e distribuição, e Resultados preserva a análise e evidência de execuções. A navegação altera qual região está exposta. Ela não constitui ação do Runner.

## Etapa 6.1 - Laboratório experimental

13/12/2026. Laboratório percorre sua própria rota `#laboratorio`. A navegação disponibiliza três regiões de trabalho em desktop, com seletor de cenários à esquerda, configuração no centro e execução à direita. No menu estreito, os cenários recolhem e Ver execução leva ao acompanhamento. Os títulos, valores técnicos, leiaute e estados usam os tokens da Etapa 5.1. A área utiliza margens fluidas, com barra de cenários em 218-255 px e execução em 305-372 px em desktop. Em 1440 × 900, a barra ficou com aproximadamente 230 px e a execução com 346 px.

O seletor mostra os oito cenários reais com ícones e textos. A configuração exibe os campos próprios do roteiro, organizados em publicação e condição, condição de rede quando aplicável, e demanda e limites. Grupos, importação JSON, planejamento de rede, métricas de apoio e configuração avançada continuam disponíveis. O painel de execução mostra as etapas, orçamento, confirmação aplicada, requisições, gráficos, grupos e histórico quando o Runner tem esses dados. Em desktop, o painel rola internamente e mantém as ações de execução acessíveis no cabeçalho. Sem uma rodada, a tela indica o estado vazio. As telas de disponibilidade usam a observação do Controller e o link para Infraestrutura.

### Locais e instâncias

Os elementos `#laboratorio` e `#clientes` mantêm seus IDs, formulários e ouvintes originais. Na rota própria, a região selecionada é apresentada no elemento principal. Preparar aula e Avançado continuam usando a gaveta existente junto ao player, com os mesmos nós e o consentimento WAN único. A apresentação da área de Clientes permanece a anterior, agora sem a exibição incidental do Laboratório ou do player. Infraestrutura, Resultados e Arquitetura mantêm suas seções. Quando Reproduzir recorte é acionado explicitamente em Laboratório, a seleção existente leva ao player dedicado e passa pela mesma permissão do Runner.

A revisão visual identificou formulários que excediam o cartão na base, uma navegação por cartões que empurrava os controles para outra dobra de tela e o estado do executor pouco distinguível das ações. Após a primeira implementação, a inspeção levou a corrigir a posição das ações de rede em relação ao formulário, encurtar a navegação em telas de 720 px de altura e dar largura integral às condições longas no celular. Em paisagem, a configuração passou a ficar ao lado do seletor recolhido, com o primeiro campo integralmente visível em 844 × 390. Os cartões de roteiro viraram uma lista compacta e as operações de execução seguem em suas regiões condicionais.

### Arquivos de implementação

| Arquivo | Alteração |
|---|---|
| `portal/index.html` | Composição do Laboratório, controles de navegação, cabeçalho de execução e região original de consentimento. |
| `portal/static/lab.css` | Layout dedicado, escalas, formulários, leitura da execução e reflow móvel. |
| `portal/static/lab.mjs` | Reutilização das regiões nos contextos de navegação, agrupamento de campos, identificação de cenário e estado visual do Runner. |
| `portal/static/portal.mjs` | Seleção independente de destinos por hash e encaminhamento explícito do recorte ao player. |

### Capturas das Etapas 6.0 e 6.1

O conteúdo de validação, os parâmetros do roteiro, as respostas e a resolução de cada par são equivalentes. Na linha de base, os roteiros foram enquadrados na seção de configuração, que aparecia depois da lista de cartões. As respostas do Runner e Controller nesta galeria são fixtures locais.

| Estado | Antes | Depois |
|---|---|---|
| Laboratório sem rodada | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/00-laboratorio-vazio.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/00-laboratorio-vazio.png) |
| Eficiência do cache | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-cache.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-cache.png) |
| Latência e distância | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-latency.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-latency.png) |
| Banda e congestionamento | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-bandwidth.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-bandwidth.png) |
| Jitter e perda | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-impairments.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-impairments.png) |
| Streaming adaptativo | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-abr.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-abr.png) |
| Balanceamento | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-routing.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-routing.png) |
| Disponibilidade e failover | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-availability.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-availability.png) |
| Personalizado | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/cenario-custom.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/cenario-custom.png) |
| Editor de grupo | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/custom-grupos.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/custom-grupos.png) |
| Execução e topologia | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/execucao-ativa.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/execucao-ativa.png) |
| Histórico técnico | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/historico-tecnico.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/historico-tecnico.png) |
| Desktop 1280 × 720 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/desktop-1280.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/desktop-1280.png) |
| Desktop 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/desktop-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/desktop-1920.png) |
| Mobile em retrato | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/mobile-retrato.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/mobile-retrato.png) |
| Mobile em paisagem | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/mobile-paisagem.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/mobile-paisagem.png) |
| Mobile 320 px | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/mobile-320.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/mobile-320.png) |
| Fronteira com Clientes | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/00-clientes-e-fronteira.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/00-clientes-e-fronteira.png) |

[Menu móvel](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/mobile-retrato-menu.png) · [Importação JSON](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/importacao.png) · [Runner indisponível](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/runner-indisponivel.png) · [Cancelamento interceptado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/execucao-cancelada.png) · [Medições antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/antes/medicoes.json) · [Medições depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapas60-61/depois/medicoes.json)

Na raiz do checkout, no PowerShell com Node.js 22 e Chrome local, execute `node .\evidence\phase05\20261213-minicdn20-etapas60-61\validacao-laboratorio.cjs depois`. O comparativo usa um perfil descartável, bloqueia a rede e intercepta os serviços. As capturas Antes foram produzidas na base anterior à edição. A regressão compartilhada está em `regressao.cjs` na mesma pasta.

A validação cobre Chrome em desktop e emulação móvel. Runner, Controller, rede experimental e clientes virtuais permaneceram representados por respostas isoladas. O roteiro de disponibilidade continua observacional. A área de Clientes está documentada na Etapa 6.2. [Validação por etapa](validation.md#minicdn-20---etapas-60-e-61)

## Etapa 6.2 - Clientes virtuais e distribuição de carga

13/12/2026. Foram confrontados o planejamento original, a implementação atual, a auditoria 6.0, a rota da Etapa 6.1 e as evidências anteriores. O HTML original foi aberto no Chrome local com a rede bloqueada. Sua navegação e suas superfícies técnicas orientam a hierarquia. Os dados e controles de Clientes seguem a implementação real. [Protótipo no Chrome](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/referencia-prototipo.png)

### Diagnóstico e dados disponíveis

A base já tinha rota própria, mas grupos e entrega HTTP apareciam em uma coluna de cartões com aproximadamente 812 px em uma janela de 1920 px. A cada grupo se repetiam os controles de quantidade e encerramento. Disponibilidade, fase e mensagens de comando usavam a mesma linha, com atualizações do polling sobrescrevendo o retorno de operações. Em mobile, os textos corridos misturavam contagens, estados e rotas. A movimentação dos mesmos elementos para a gaveta de Avançado permaneceu como na Etapa 6.1.

O gerador cria consumidores virtuais com entrada, mídia, perfil, carga de trabalho e limites do plano. O estado starting cobre espera pela entrada e inicialização da rota. A meta configurada pode divergir dos consumidores ativos, e os estados terminais do grupo podem refletir mais admissões históricas que a meta atual. O navegador convencional usa uma sessão própria.

| Funcionalidade | Fonte e momento | Localização na Etapa 6.2 | Dependências, riscos e protótipo |
|---|---|---|---|
| Grupos e concorrência planejados | draft no Laboratório. Quantidade, destino, política, carga, chegada, intervalo, duração, limite, mídia, versão e perfil | Indicador, distribuição planejada, lista do rascunho e inspeção. Edição e importação no Laboratório | Rascunho local pode divergir do roteiro enviado. O cenário submetido continua em Resultados. Editor real ausente no protótipo |
| Disponibilidade e fase | /api/lab fornece heartbeat, active, fase, modo, condição e W2. /api/lab/runs/{id} fornece estado gravado | Faixa de situação com saúde, fase, identificador e motivo quando informado | Distinguir fase de saúde. Uma amostra anterior recebe a indicação de último retrato. Estados ilustrativos no protótipo |
| Grupos do gerador | live.groups informa configured, starting, active, completed, cancelled, failed, stopped, destination, workload, routes, attempts, bytes e errors | Visão geral, lista da rodada e inspeção | Snapshot agregado. Campo ausente fica indisponível. Ausente como ferramenta no protótipo |
| Seleção e distribuição | destination indica Edge 01, Edge 02, Origin direto ou automatic. routes agrupa ativos por destino atribuído. live.activity pode conter políticas nos eventos | Barras com escala comum e valores absolutos, rotas reportadas e políticas registradas | Selecionar Automático expressa o plano. Destino sem servidor reconhecido fica não confirmado. Origin direto só aparece quando informado. Topologia ilustrativa no protótipo |
| Entrega HTTP e identificação do Edge | live.delivery agrupa tentativas, bytes, taxa, erros, cancelamentos quando presentes e cache pelo destino da requisição. A amostra live.recent informa observed_edge via X-Edge-ID quando presente | Entrega HTTP recolhível, com contagem separada de respostas identificadas e de amostras sem Edge confirmado | Amostra recente do gerador de até 48 itens. Cabeçalho identifica uma resposta e não comprova toda a distribuição por consumidor. Mecanismos ausentes no protótipo |
| Resize e encerramento de grupo | As mesmas ações resize e stop passam por act() e pelo recibo do Runner | Ações na inspeção, com campo em edição separado da meta e confirmação ou erro | Rodada exploratória em execução, gerador presente e grupo sem encerramento. W2 bloqueia mudanças. WAN fixa resize. Sem operações individuais ou novos limites. Ausentes no protótipo |
| Cancelamento e resultado | A ação cancel usa a rodada ativa e aguarda o estado terminal | Botão na faixa de estado durante a rodada. Resultados mantém o histórico | O Runner mantém o fechamento e a restauração. Ação real ausente no protótipo |
| Teste rápido, navegador e Avançado | platform.quick separa meta, snapshot e último relatório de clientes rápidos. A sessão real continua no player | Resumo de consumidores rápidos quando informado e ligação ao player. Operações seguem no Teste rápido. Preparar aula e Avançado continuam disponíveis | Os consumidores rápidos ficam fora das contagens da rodada e do rascunho. A simultaneidade desses contextos está ausente no protótipo |

### Apresentação e continuidade

A visão geral ocupa uma faixa única. A distribuição apresenta colunas lado a lado e a lista divide espaço com a inspeção em desktop. Até 900 px, a seleção leva ao cabeçalho da inspeção no fluxo vertical, com as ações antes da ficha técnica. O foco volta ao botão de origem ao fechar a inspeção. As cores, divisões e fontes reaproveitam os tokens das etapas anteriores.

O módulo clients.mjs projeta os estados recebidos de lab.mjs. O rascunho, a rodada, a trava de ação e as consultas seguem compartilhados. O polling existente roda a cada 1.400 ms e na troca de hash. Seleção e leitura dos detalhes são interações locais.

| Arquivo | Alteração |
|---|---|
| portal/index.html | Visão geral, distribuição, lista, inspeção, entrega e acesso contextual ao Laboratório e ao player |
| portal/static/clients.css | Composição fluida, colunas, barras, encaixe móvel e estados de interação |
| portal/static/clients.mjs | Agregação, projeção dos snapshots, seleção e controles de grupo |
| portal/static/lab.mjs | Ligação com o rascunho, os snapshots, o polling e os comandos já existentes |
| portal/static/portal.mjs | Foco no título ao entrar em Clientes |
| evidence/phase05/20261213-minicdn20-etapa62 | Comparativo, regressão anterior reaproveitada, capturas, medidas e inventário |

### Capturas e revisão visual

Os pares usam resoluções e dados isolados equivalentes. A inspeção anterior estava embutida na lista. No redesenho, ela abre quando o operador seleciona um grupo.

| Estado | Antes | Depois |
|---|---|---|
| Runner ocioso, 1440 × 900 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/01-ocioso-1440.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/01-ocioso-1440.png) |
| Runner indisponível, 1440 × 900 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/02-runner-indisponivel-1440.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/02-runner-indisponivel-1440.png) |
| Origem da transição no Laboratório | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/03-origem-laboratorio-1440.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/03-origem-laboratorio-1440.png) |
| Grupos configurados e plano, 1440 × 900 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/04-plano-1440.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/04-plano-1440.png) |
| Distribuição planejada, 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/05-plano-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/05-plano-1920.png) |
| Inspeção de grupo, 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/06-inspecao-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/06-inspecao-1920.png) |
| Preparação sem snapshot, 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/07-preparacao-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/07-preparacao-1920.png) |
| Rodada ativa, 1920 × 1080 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/08-execucao-observada-1920.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/08-execucao-observada-1920.png) |
| Rodada ativa, 1280 × 720 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/10-execucao-1280.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/10-execucao-1280.png) |
| Mobile 390 × 844 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/11-mobile-390.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/11-mobile-390.png) |
| Inspeção em 390 × 844 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/12-mobile-inspecao-390.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/12-mobile-inspecao-390.png) |
| Mobile 320 × 640 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/13-mobile-320.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/13-mobile-320.png) |
| Mobile 430 × 932 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/14-mobile-430.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/14-mobile-430.png) |
| Mobile em paisagem 844 × 390 | [Antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/15-mobile-paisagem.png) | [Depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/15-mobile-paisagem.png) |

[Bloqueio W2](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/09-bloqueio-w2-1920.png) · [Entrega HTTP](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/09b-entrega-http-1920.png) · [Rodada cancelada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/16-cancelado-1440.png) · [Motivo da falha](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/17-falha-1440.png) · [Rodada concluída](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/18-concluido-1440.png) · [Teste rápido separado](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/19-consumidores-teste-rapido-1440.png) · [Medições antes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/antes/medicoes.json) · [Medições depois](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa62/depois/medicoes.json)

A revisão das capturas levou a reduzir a altura de cabeçalhos e aproximar as ações do título da inspeção. Aos 320 px, as regiões empilham e a distribuição e os grupos ficam disponíveis por rolagem vertical. O Origin só aparece quando informado. A tela mantém o último retrato da rodada observada na página. O histórico de outras execuções fica em Resultados.

Na raiz do checkout, execute no PowerShell com Node.js 22 e Chrome local.

~~~powershell
node .\evidence\phase05\20261213-minicdn20-etapa62\validacao-clientes.cjs depois
~~~

O perfil é descartável e as requisições são interceptadas. As capturas de referência foram gravadas antes da edição. A revisão visual abrange Chrome desktop e emulação móvel. [Validação e limitações](validation.md#minicdn-20---etapa-62)

Etapa 6.2 validada. A integração posterior está registrada no relatório consolidado abaixo.

## Etapa 6 - Consolidação dos ambientes técnicos

O recorte acadêmico revisitou o planejamento original, a auditoria 6.0, o Laboratório 6.1 e a validação de Clientes 6.2. O protótipo foi aberto na página Infraestrutura em Chrome isolado. A referência inspirou a hierarquia da inspeção. Os estados e os caminhos exibidos vêm do contrato da MiniCDN. [Referência no navegador](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/00-referencia-prototipo.png)

| Etapa | Implementação |
|---|---|
| 6.2 · Clientes | Mantida a implementação dedicada, com rascunho, rotas reportadas, inspeção, ações existentes e entrega HTTP. A nova verificação percorreu as quatro rotas com rascunho e rodada em andamento |
| 6.3 · Infraestrutura | Caminho HLS em três grupos, Origin na VPS, Edges e consumidores, com acesso direto descrito à parte. Controller e Runner ficam no plano de controle. O estado dos Edges abre a inspeção existente com métricas preservadas. A última reatribuição aparece quando o Controller a reporta |
| 6.4 · Resultados | Seleção por nome, condição e estado. Rodadas e gráficos lado a lado. Plano, diagnósticos e arquivos em regiões recolhíveis, com atalho de exportações ao lado do seletor |
| 6.5 · Integração | Escala comum de títulos, ritmo vertical, superfícies, valores técnicos e foco de entrada nas rotas. A composição de Laboratório e Clientes continua dedicada e usa os mesmos elementos compartilhados |

### Complemento à matriz funcional

| Funcionalidade | Fonte existente | Apresentação e limite |
|---|---|---|
| Topologia de distribuição | Arquitetura operacional e fontes configuradas no portal | Setas para o fluxo possível de conteúdo. Uma seta não comprova entrega. O upstream local, quando informado, fica identificado como recorte experimental |
| Saúde e medidas | GET /api/edges, observações do navegador já existentes e heartbeat de GET /api/lab | Processo e entrega separados. Amostra anterior sinalizada quando a consulta falha. Origin sem medição direta. CPU, memória e outros valores ausentes ficam indisponíveis |
| Serviços, cache, consumidores e roteamento | Inventário e modos de cache que o Runner já envia, player local, Teste rápido e decisões do Controller | Inspeção e leituras independentes. A visão de grupos das rodadas permanece em Clientes. A reatribuição exige previous_edge e edge_id distintos no evento |
| Operações da Infraestrutura | Seleção da inspeção e navegação por hash | A área já era de observação. Mudanças de rede, cache, execução e restauração continuam nos seus fluxos de origem |
| Plano, métricas, diagnósticos e arquivos | Estados e artefatos publicados pelo Runner | Métricas existentes, QoE, séries, recursos, eventos e arquivos acessíveis. Falhas e resultados parciais permanecem selecionáveis. Exportação do conteúdo original |
| Comparação de resultados | Chaves de trace, posicionamento, rede e QoE já usadas em results() | Condições de comparação preservadas. O par incompatível recebe mensagem explícita. Classificações e dados dos artefatos permanecem intactos |

Arquivos de interface alterados neste recorte. Criados portal/static/technical.css e portal/static/infrastructure.mjs. Alterados portal/index.html, portal/static/controller.mjs, portal/static/portal.mjs e portal/static/lab.mjs. O renderizador de Infraestrutura saiu do módulo de cliente HTTP do Controller, que conserva as funções de consulta, observação e sessão. Nenhuma mudança foi aplicada ao backend, aos artefatos experimentais ou ao artigo.

### Galeria da apresentação

| Estado | Captura |
|---|---|
| Clientes sem execução · 1366 × 768 | [Tela](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/01-clientes-ocioso-1366.png) |
| Clientes com distribuição · 1366 × 768 | [Tela](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/03-clientes-distribuicao-1366.png) |
| Laboratório · 1366 × 768 | [Tela](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/02-laboratorio-1366.png) |
| Infraestrutura · 1366 × 768 e 1920 × 1080 | [Projetor](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/04-infra-topologia-1366.png) · [Desktop](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/05-infra-topologia-1920.png) |
| Inspeção e indisponibilidade · 1280 × 720 | [Inspeção](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/06-infra-inspecao-1280.png) · [Edge indisponível](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/07a-edge-indisponivel-1280.png) · [Consulta indisponível](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/07-infra-indisponivel-1280.png) |
| Resultados · 1440 × 900 | [Métricas e gráficos](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/08-resultados-1440.png) · [Exportações](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/09-resultados-exportacoes-1440.png) · [Falha e resultado parcial](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/10-resultados-falha-1440.png) |
| Mobile em 390 px | [Infraestrutura](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/11-infra-mobile-390.png) · [Resultados](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/12-resultados-mobile-390.png) · [Clientes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-etapa6/13-clientes-mobile-390.png) |

A revisão visual levou a ampliar os gráficos, aproximar o acesso aos arquivos da seleção e tornar claras as ramificações no diagrama. O tamanho das telas representa as resoluções de apresentação. A projeção física e as operações de rede foram mantidas fora da validação. [Verificações e reprodução](validation.md#minicdn-20---consolidação-da-etapa-6)

## Encerramento da reformulação - Etapas 7, 8 e 10

A matriz suplementar e os registros das Etapas 1 a 6 fundamentam a avaliação final da interface. A publicação utiliza o fluxo do Media Manager.

| Etapa | Entrega |
|---|---|
| 7 · Avançado | Cabeçalho, formulários e mensagens no padrão técnico do portal. A W2 agrupa preparação de cache e execução da condição, com seus mesmos controles, estados, bloqueios e parâmetros A-I |
| 8 · Arquitetura | Índice, conteúdo, ferramentas e inspetor usam os tokens do portal. O inspetor fica ao lado do diagrama em telas amplas e abaixo quando é preciso reservar espaço ao desenho. Os dados dos capítulos e a geometria original dos desenhos foram preservados |
| 10 · Preparação acadêmica | Preparar aula apresenta a disponibilidade do Runner, a situação da janela, o andamento conhecido e os recortes listados. Foram mantidos o fluxo explícito, o retorno ao player e a região de Laboratório compartilhada. O manual inclui uma sequência para a apresentação |

O inventário real de Arquitetura tem **14 capítulos e 47 visualizações**. O registro anterior mencionava 46. O arquivo architecture-data.js permaneceu intacto, com SHA-256 C90D6DFEB7D035DA91F138DC992F9B00EF52D16EDD45EE02ABFB80EA5B3F9C90. A aba continua didática. A VPS permanece como Origin principal e a prévia pode ser aberta com os serviços desligados.

### Matriz suplementar de encerramento

| Funcionalidade | Localização, dependências e preservação |
|---|---|
| Campanhas e W2 | Avançado preserva as nove condições, seleção de mídia e Edge, taxa aplicável, preparo 72/120 s, autorização, progresso fracionado, recorte verificado, condição e reprodução. Os comandos, selagem, revalidação, coleta, validade, bloqueios e arquivos continuam no fluxo existente |
| Preparar aula | openQuick("prepare") abre o roteiro ABR. Revisar plano chama POST /api/lab/scenario. O formulário conserva publicação, Edge e duração. A estimativa usa catálogo e orçamento. No perfil WAN, wan-open exige ação do operador. Preparar recorte envia submit com prepare_only, ABR e rede em baseline. A página acompanha os snapshots e recibos existentes |
| Guardas e reutilização | Runner, publicação adaptativa, ausência de rodada concorrente e cotas admitem o preparo quando aplicáveis. O Runner registra recortes confirmados com validade. Usar recorte envia prepared_id, qualidade e plano compatível. A revalidação confere status, HIT, tamanho e hash, e só depois a apresentação pode habilitar o play |
| Arquitetura | Dados, UML, sequências, protocolos, árvores e simuladores conceituais preservados. Seleção, inspeção, zoom, ajuste, ampliação e SVG são locais. Infraestrutura mantém suas amostras operacionais em outra aba |
| Streaming e ambientes técnicos | Permanecem o catálogo, as políticas e controles da sessão, o mesmo vídeo e HLS, os dois painéis, as dez categorias do Teste rápido, Laboratório, Clientes, Resultados, históricos e exportações. O vínculo entre os ambientes foi conferido contra a matriz suplementar conhecida |

Arquivos de interface. Criado portal/static/advanced.css. Atualizados portal/index.html, portal/static/lab.mjs, portal/static/portal.mjs, portal/static/architecture.css e portal/static/architecture.js. O material de validação fica em evidence/phase05/20261213-minicdn20-final. O guia rápido integra o manual existente, com atualização dos registros de validação, progresso e defesa.

### Galeria final

| Ambiente | Captura isolada |
|---|---|
| Início e player | [Catálogo](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/01-inicio-1366.png) · [Player com dois painéis](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/14-player-dois-paineis-1366.png) |
| Ambientes técnicos | [Laboratório](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/02-laboratorio-1366.png) · [Clientes](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/03-clientes-1366.png) · [Infraestrutura](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/04-infraestrutura-1366.png) · [Resultados](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/05-resultados-1366.png) |
| Avançado | [Campanha W2](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/06-avancado-1366.png) |
| Preparar aula | [Entrada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/07-preparar-aula-1280.png) · [Mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/07b-preparar-aula-mobile-390.png) · [Revisão](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/08-preparar-aula-revisao-1280.png) · [Progresso](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/09-preparar-aula-progresso-1366.png) · [Recorte disponível](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/10-preparar-aula-recorte-1280.png) |
| Arquitetura | [Sistema e inspetor](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/11-arquitetura-sistema-1920.png) · [Sequência ampliada](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/12-arquitetura-sequencia-1920.png) · [Mobile](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/13-arquitetura-mobile-390.png) · [Prévia local](https://github.com/MHorsford/minicdn-full/blob/main/evidence/phase05/20261213-minicdn20-final/15-arquitetura-previa-local-1280.png) |

[Guia rápido para a apresentação](manual-operacional.md#guia-rápido-para-apresentação-em-sala) · [Validação final](validation.md#minicdn-20---validação-final-da-interface)

## Distribuição e primeira instalação

O repositório [minicdn](https://github.com/MHorsford/minicdn) é o ponto de partida do integrante. O [minicdn-full](https://github.com/MHorsford/minicdn-full) preserva o acervo técnico e experimental.

| Fluxo | Localização e dependências |
|---|---|
| Instalar ou revalidar | install.sh e scripts/setup.py. O Origin autorizado fica em .env.edges, local. A checagem reutiliza o socket local do Runner |
| Diagnosticar | doctor.sh. Distingue dependências, socket, Compose, redes e portas. A consulta HTTPS de saúde do Origin exige opção explícita |
| Iniciar, atualizar e parar | start.sh, stop.sh e scripts/platform.sh. O primeiro start cria o workspace. Os seguintes reutilizam imagens compatíveis e mantêm os volumes. O manual documenta a migração da configuração antiga |
| Escopo | A distribuição publica a implementação existente da MiniCDN 2.0. A evolução do Adaptive Request Routing permanece fora desta entrega |

[Manual de instalação](instalacao.md) · [Validação da distribuição](validation.md#minicdn-20---instalação-e-distribuição)

## Capas e acesso administrativo

O Media Manager oferece capa opcional para vídeos novos e existentes. O portal usa o caminho opcional no catálogo e preserva a apresentação gráfica quando não há imagem. Admin abre o painel autenticado em nova aba. Preparar aula continua no Laboratório. [Operação e rollback](operations.md#capa-opcional-e-acesso-ao-admin)
