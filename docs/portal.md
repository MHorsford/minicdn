# Portal multimídia e métricas de reprodução

O portal reúne catálogo, reprodução HLS e acompanhamento da sessão. A [seleção de rota](controller.md#reavaliação-durante-a-reprodução) escolhe o servidor. A [adaptação de qualidade](adaptive-hls.md) escolhe a representação do vídeo.

## Iniciar e parar

No perfil integrado, execute `./start.sh` e `./stop.sh` no Debian. O [manual do integrante](manual-operacional.md) explica como instalar, selecionar o servidor, usar os painéis rápidos e exportar os resultados.

## Perfil avulso da 04.3

Execute os comandos na raiz do repositório no Debian WSL2. O arquivo compartilhado dos Edges indica o Origin HTTPS autorizado. O portal fica em http://127.0.0.1:8090. Essa origem deve coincidir com a política CORS do catálogo e das três fontes.

~~~bash
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml up -d --wait
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml up -d --build --wait
~~~

~~~bash
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml stop
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml stop
~~~

Parar mantém os volumes de cache. Se usar somente Origin direto, suba só o portal. O navegador consulta a API e usa a fonte escolhida para cada objeto HLS. A configuração no Docker é pública e limitada às origens HTTP(S) declaradas. O painel administrativo continua independente.

### Ambiente local isolado

A suíte em tests/run-phase04-3.sh cria Origin, catálogo, portal e Edges efêmeros com HLS sintético, portas de loopback e caches exclusivos. Ela encerra os ambientes após o ensaio. Para uso interativo com um Origin local já configurado, aponte PORTAL_CATALOG_ORIGIN para o proxy local com catálogo e PORTAL_DIRECT_ORIGIN para o Origin estático. Aponte o upstream dos Edges locais ao mesmo Origin por uma rede de laboratório compartilhada. Use projetos e caches separados dos Edges que apontam para a VPS.

Por exemplo, com o catálogo local em 47089, o Origin local em 47080 e os Edges desse laboratório em 47181/47182:

~~~bash
PORTAL_CATALOG_ORIGIN=http://127.0.0.1:47089 \
PORTAL_DIRECT_ORIGIN=http://127.0.0.1:47080 \
PORTAL_EDGE_01=http://127.0.0.1:47181 \
PORTAL_EDGE_02=http://127.0.0.1:47182 \
docker compose -p minicdn-portal-local -f compose.portal.yml up -d --build --wait
~~~

~~~bash
docker compose -p minicdn-portal-local -f compose.portal.yml stop
~~~

A origem do navegador continua 8090. Antes de testar outro portal, pare o projeto que usa essa porta. A suíte verifica o espaço de redes Docker antes de iniciar os contêineres. PORTAL_TEST_NETWORK permite reutilizar uma bridge vazia de laboratório identificada por rótulo. Nenhum cache definitivo é usado no teste.

## Usar o Streaming

1. Em Início, escolha Assistir agora em uma publicação ou use Player e controles. No player, selecione a publicação, a fonte e, para ABR, a qualidade inicial. Automática (ABR) permite ao HLS.js decidir a qualidade do vídeo ao longo da reprodução. No perfil integrado, o Controller habilita a seleção automática de servidor. No perfil avulso, essa opção depende do overlay local descrito abaixo.
2. Inicie a sessão. A primeira requisição HLS só é feita depois da ação. A escolha de vídeo ou fonte vale para a sessão inteira. Encerre para selecionar outro destino. Em ABR, altere a qualidade sem trocar a fonte.
3. Use os controles do vídeo para pausar e buscar. Observe as três etapas de qualidade e os eventos. Exporte JSON durante a sessão ou depois do encerramento.
4. Consulte o estado do catálogo. A atualização consulta todas as páginas e substitui a lista após a última página. A cada 60 s com a aba visível, a aplicação tenta atualizar. A falha mantém a última cópia completa em memória e exibe sua idade. Uma página nova começa com a consulta pública.

No perfil avulso original da 04.3, as áreas além do Streaming tinham escopo limitado. A [operação integrada atual](wan-integration.md) inclui Infraestrutura CDN, Clientes virtuais, Laboratório experimental e Resultados.

## Como interpretar as medições

| Métrica | Método e limite |
|---|---|
| Startup | Relógio monotônico da ação até o primeiro evento playing. O primeiro quadro é uma medida adicional. Falha ou bloqueio de autoplay antes do início deixam startup e stalls indisponíveis. |
| Interrupção | Espera após o primeiro playing com relógio de mídia parado e até 0,12 s de buffer contínuo, confirmada por uma amostra após 300 ms. A duração começa no sinal de espera e termina quando o relógio avança ou a sessão muda de estado. Pausa, seek e fim têm eventos próprios. A cadência de coleta é nominalmente 120 ms. |
| Rebuffering ratio | 100 × segundos em interrupção / (segundos ativos + segundos em interrupção). O tempo ativo é estimado pela progressão de mídia dividida pela velocidade de reprodução. |
| Buffer | Fim do único intervalo que contém o playhead menos a posição atual, em segundos. Sem intervalo contíguo, retorna 0 observado. Antes de haver estado de vídeo, fica indisponível. |
| Qualidade | Solicitada pela seleção, baixada pelo evento de fragmento concluído e apresentada pela concordância entre fragmento no cursor, timestamp e dimensões do quadro. O raster apresentado pode estar disponível enquanto a representação é indeterminada. |
| Bitrate reproduzido | Média ponderada pelo tempo de mídia amostrado em cada qualidade, usando a taxa média do catálogo para aquela representação. O JSON inclui os segundos cobertos. É estimativa de bitrate do conteúdo, com incerteza nas trocas e nos intervalos sem atribuição. |
| Throughput | Para cada segmento com ida à rede confirmada, bits de corpo divididos pelo tempo entre a primeira leitura do corpo e seu término. O JSON distingue tempo até headers, primeira leitura de corpo e tempo total. Trata-se de goodput observado pelo navegador, incluindo efeitos do cliente, sem estimar capacidade de enlace. |
| Estimativa de ABR | Valor interno do HLS.js depois de receber fragmentos, em bit/s. É separado do throughput observado e do bitrate de conteúdo. |
| Cache e correlação | Timing-Allow-Origin permite observar Resource Timing. A entrega só recebe estado de cache e X-Request-ID atribuídos a esta sessão quando a transferência pela rede é confirmada. Um cabeçalho vindo de objeto possivelmente armazenado fica registrado separadamente como leitura bruta. |

O arquivo exportado tem versão de esquema, run_id, session_id, UTC e offsets monotônicos. Registra a mídia por ID e versão, fonte manual, estado de conclusão, métricas, eventos e requisições. Inclui o erro observado e mantém null para dados indisponíveis. A sessão conserva no máximo 2.500 eventos e 2.500 requisições e informa descartes. A interface mostra os 40 registros mais recentes de cada série.

## Controle do cache

O loader usa GET para URLs canônicas com credenciais omitidas e redirecionamentos recusados. A rota aceita apenas os caminhos HLS canônicos da versão escolhida e os destinos declarados. O seletor define a política HTTP do navegador para cada sessão. Em dois acessos de rede ao mesmo objeto, o primeiro pode registrar MISS e o segundo HIT. Use um contexto isolado para ensaios completos. [Política atual e testes](wan-validation.md#modo-de-reprodução-no-portal)

No modo Normal, o Origin segue a política de cache habitual do navegador. No modo Experimental, o loader força transferência por Fetch. Na versão da VPS implantada no F04-DEPLOY, o Origin oferece Timing-Allow-Origin e seu X-Request-ID não está exposto ao cliente. O Origin local expõe o ID para as origens configuradas. As operações produzidas nesta subetapa ficam locais, e o smoke remoto é somente leitura.

[Validação](validation.md#fase-043---portal-e-qoe) · [HLS.js API](https://github.com/video-dev/hls.js/blob/v1.7.4/docs/API.md) · [W3C Resource Timing](https://www.w3.org/TR/resource-timing/)

## Seleção automática de servidor e infraestrutura

No overlay local da 04.5, a escolha de fonte automática habilita o seletor de políticas e apresenta Edge, política e motivo da rota. A qualidade Automática (ABR) continua independente. A área Infraestrutura CDN mostra a saúde, amostras das duas classes, distribuição de sessões e decisões. O perfil padrão do portal mantém seleção manual e sinaliza que a infraestrutura exige o Controller local. [Comandos do laboratório](controller.md#iniciar-o-laboratório)

## Laboratório experimental e resultados

A 04.6 habilita as cinco áreas no perfil local. Resultados reúne execuções, estados parciais e exportações. Streaming separa HIT e MISS confirmados, transferências de rede, cache do navegador e amostras sem atribuição. Séries mostram buffer, vazão de segmentos e bitrate, com filtros de eventos e requisições. Na configuração avaliada na 04.6, o perfil experimental manteve respostas downstream dos Edges em `no-store` e usa recarregamento somente para Origin direto no navegador. [Operar os perfis](experiment-lab.md)

## Revisão do modo experimental

Abra um perfil de navegador dedicado ao iniciar uma medição e mantenha-o nas repetições controladas. Na avaliação da 04.6.1, o loader recarregava objetos no Origin direto e os Edges experimentais usavam `Cache-Control: no-store` downstream. A exportação separa observações da rede, cache do navegador e amostras inconclusivas. Em rota automática local, o máximo de uma retentativa por política de manifesto, playlist e segmento reduz o tempo até a falha fatal que pode acionar o Controller. O diário separa falha, decisão, retomada e stalls. [Método, limites e ensaios](performance-stability.md)

## Normal e Experimental

Selecione o modo antes de iniciar uma sessão. Experimental é o padrão e exige confirmação de capacidade no Edge. Se um Edge ainda estiver na versão anterior, recrie os contêineres locais para o Nginx renderizar o template atualizado. Use o mesmo projeto para manter os volumes. Normal pode ser selecionado para uma sessão em fonte legada. Encerre a reprodução antes de trocar de modo. As duas escolhas continuam disponíveis com qualidade fixa ou ABR e com as rotas manuais ou automáticas habilitadas pelo ambiente. [Verificação, exportação e limites](wan-validation.md#modo-de-reprodução-no-portal)


Em uma instalação existente, aplique esta atualização local antes de iniciar a próxima sessão.

~~~bash
docker compose -p minicdn-edges --env-file .env.edges -f compose.edges.yml up -d --force-recreate --wait
docker compose -p minicdn-portal --env-file .env.edges -f compose.portal.yml up -d --build --wait
~~~

## Biblioteca da MiniCDN 2.0

A primeira página projeta o snapshot existente do catálogo público. Detalhes e busca ficam no navegador e não acionam vídeo. O atalho direto `/#reproducao` abre os controles preexistentes. A prévia isolada da biblioteca pode ser conferida nas capturas ou com o verificador local, sem iniciar o portal integrado. [Etapa 2 e evidências](interface.md#avaliação-sem-infraestrutura)

## Player da MiniCDN 2.0

Em `#reproducao`, Configurações mantém os seletores operacionais, Teste rápido abre o painel conectado à sessão, e Estatísticas para nerds abre as vistas Compacto, Detalhado e Séries e histórico. Os dois painéis podem ficar abertos juntos sobre o vídeo e têm posições, tamanho e minimização independentes. Use Encerrar sessão para concluir o registro. Quando os controles sobre o vídeo recolherem, use mouse, toque ou teclado para mostrá-los. Séries e histórico abre o acompanhamento com filtros de eventos, tipo de objeto e entrega, inclusive na tela cheia do contêiner. [Painéis e validação](interface.md#etapa-4---estatísticas-para-nerds)

## Vitrine e navegação no streaming

Na página inicial, use Buscar por título, o ícone Atualizar catálogo ou Player e controles, junto da biblioteca. As setas do destaque percorrem as publicações disponíveis. Em telas estreitas, Menu abre os mesmos destinos e ações. Escape fecha o menu e retorna o foco ao botão. [Comparação da Etapa 5.1](interface.md#capturas-comparativas-da-etapa-51)
