# Manual operacional da MiniCDN 2.0

O perfil integrado usa o Origin administrado pela equipe. O portal, os Edges e o Runner rodam localmente. O [manual de instalação](instalacao.md) reúne requisitos, comandos, atualização e solução de problemas.

## Iniciar e parar

Os comandos a seguir pressupõem a [configuração dos endereços](instalacao.md#endereços-da-infraestrutura) e o terminal na raiz do projeto no WSL2.

~~~bash
./install.sh
./start.sh
./doctor.sh
~~~

Abra o [portal local](http://127.0.0.1:8090). O diagnóstico padrão usa apenas o ambiente local. Para conferir o Origin configurado, execute `./doctor.sh --origin`, que consulta apenas `/healthz` por HTTPS. Encerre com `./stop.sh` após restaurar as intervenções e encerrar sessões e rodadas. [Diagnóstico detalhado](instalacao.md#7-solução-de-problemas)

## 5. Streaming e todos os painéis rápidos

Em Início, escolha uma mídia publicada e use Assistir agora. Player e controles também dá acesso direto ao Streaming. No player, revise a fonte, o modo e a qualidade e clique em Iniciar sessão. Para ABR, escolha uma publicação adaptativa e Automática (ABR) em Qualidade HLS. O seletor Fonte do vídeo define Origin direto, Edge 01, Edge 02 ou Seleção automática de servidor. O modo Experimental controla o cache HTTP do navegador quando a fonte confirma a política. A entrega normal do catálogo e do vídeo dispensa abrir janela WAN. Veja a fonte real e a política em Servidor conectado.

Abra Teste rápido na barra do player e use o seletor de categoria. Estatísticas para nerds pode permanecer aberto junto com o Teste rápido. Use Restaurar para retirar a intervenção daquele painel. Há um perfil NetEm rápido ativo por vez. Aguarde a confirmação do executor antes de abrir outra intervenção, especialmente se o tratamento anterior ainda precisar ser restaurado.

| Painel | Procedimento |
|---|---|
| Eficiência do cache | Escolha mídia e representação, encerre o vídeo e os virtuais, selecione um Edge e clique em Solicitar / repetir. Autorize a janela WAN quando solicitada e repita o comando. O Runner pede o mesmo primeiro segmento duas vezes numa zona isolada. No teste válido, espere MISS seguido de HIT. |
| Streaming adaptativo | Com o vídeo tocando por um Edge em qualidade automática, aplique uma banda, como 2 Mb/s, e observe buffer, qualidade e bitrate. Use Livre e Aplicar banda, ou Restaurar, para voltar à condição normal. Para comparar com qualidade fixa, repita com a mesma mídia, Edge e perfil. O tempo de reação varia com o buffer e o conteúdo. |
| Largura de banda | Selecione Entrega do player atual ou o enlace Cliente-Edge desejado. Defina a banda agregada e aplique. Para compartilhar a fila, adicione virtuais no mesmo Edge do player. Use vazão e QoE observadas para interpretar o efeito. |
| Latência | Escolha Cliente-Edge, atraso adicional e sentido. Um exemplo curto usa 50 ms. Em Ida e volta, o valor é por sentido. Confira a confirmação do executor e compare a duração das respostas com a condição livre. |
| Jitter | Escolha Cliente-Edge e mantenha o atraso base constante entre os ensaios. Compare 50 ms com 0 e com 10 ms de jitter, por exemplo. Observe a dispersão dos tempos HTTP e mantenha a perda em zero nesse contraste. |
| Perda de pacotes | Escolha Cliente-Edge, aplique uma porcentagem pequena, como 1%, e compare com baseline. Observe tempos, erros e interrupções. A perda configurada é de pacotes e o TCP pode recuperar os dados. |
| Clientes virtuais | Com a mídia selecionada, escolha Edge 01, Edge 02, Automático ou, quando autorizado, Origin e a política desejada. **+** adiciona, **−** retira e Restaurar cancela todos. Leia os ativos e as rotas em Infraestrutura CDN. O padrão é até quatro virtuais e 120 s de demanda. Os MISS dos virtuais ficam sujeitos ao orçamento da janela, com tetos padrão de 120 tentativas e 96 MiB em 12 min. Para trocar destino ou política, encerre o grupo atual e abra outro. |
| Balanceamento | Escolha a política para as próximas sessões e, se quiser, aplique atraso em um Edge. Para comparar rotas, crie novas sessões em modo automático e veja a decisão e a distribuição em Infraestrutura CDN. Uma sessão em andamento mantém sua rota até ocorrer uma reatribuição confirmada. |
| Disponibilidade | Clique em Atualizar estado e confira o estado do Nginx. Infraestrutura CDN também mostra observações da entrega. |
| Restaurar tudo | Cancela os virtuais rápidos e retira os perfis de rede. O player pode continuar tocando. Para encerrar também o player, use Encerrar em Streaming. |

No modo de entrega HTTPS cotidiano, a emulação rápida atua nos enlaces locais Cliente-Edge. Para observar o efeito no próprio vídeo, aplique no Edge que o player está usando. Os enlaces Edge-Origin em rodadas WAN atuam na perna local até o gateway. O caminho direto do navegador à VPS está fora das filas dos Edges. [Caminhos e cotas](wan-integration.md)

## 6. Rodadas reproduzíveis, métricas e exportação

Para uma demonstração rápida de cache, o par MISS/HIT acima é suficiente. Para incluir Origin, abra **Avançado → Laboratório experimental → Eficiência do cache**. Selecione A · Origin direto, mantenha mídia e representação, use Revisar plano, autorize a janela se for necessário e clique em Executar condição. O Origin da condição A fica sem Edge e usa o gateway experimental no perfil WAN. Os tempos podem incluir espera de admissão. O acesso cotidiano em Streaming usa HTTPS direto.

O roteiro guiado também oferece B · Edge sem cache, C · Cache inicialmente frio e D · Cache aquecido. Rode uma condição por vez com a mesma mídia, representação, carga e limites. Use Preparar próxima condição quando disponível. O laboratório tem rodadas de latência, banda, jitter/perda, ABR e roteamento em Avançado. Para o roteiro ABR com recorte reutilizável, revise a estimativa de aquecimento, aguarde a confirmação de cache e abra Reproduzir recorte. Encurte o recorte para reduzir o custo. O aquecimento inclui todas as variantes da publicação, inclusive na comparação com qualidade fixa. A janela experimental limita consultas WAN, inclusive preparação. Use a cota autorizada pela equipe. [Operação do laboratório](experiment-lab.md#roteiros-guiados-no-portal-integrado)

| Métrica | Como interpretar |
|---|---|
| TTFB e tempo total | TTFB é a medida até o início da resposta, conforme o instrumento. Tempo total vai até o fim da transferência. Confira a fonte de cada série. Compare o mesmo segmento e representação usando caminho e SHA-256. |
| HIT, MISS e taxa de acerto | HIT indica entrega pelo cache do Edge. MISS indica que faltava o objeto. A taxa de acerto usa requisições com estado elegível. Consultas ao Origin e bytes precisam de observação separada. |
| Vazão, banda e bitrate | Vazão é a taxa medida de entrega. Banda NetEm é um teto agregado. Bitrate reproduzido descreve o conteúdo apresentado. |
| Buffer, startup e interrupções | Buffer é a duração contínua de vídeo já disponível. Startup é o tempo até o início da reprodução. Interrupções e sua duração descrevem esgotamento durante a sessão. |
| Qualidade e decisões | Leia a qualidade efetivamente apresentada e o motivo da escolha do Edge. O ABR decide qualidade. O Controller decide servidor. Os virtuais medem HTTP e a QoE vem do player real. |

1. Em Estatísticas para nerds, abra Séries e histórico para ver buffer, vazão de segmentos, bitrate e eventos. Aguarde a marca da última intervenção e use Exportar JSON antes de fechar ou recarregar a página.
2. Em Resultados, selecione a execução. Abra Arquivos da execução e baixe `r1 · requests.csv`, `requests.json`, `network.json`, `events.json` ou `routing.json` quando tiverem sido produzidos. `scenario.json` e `manifest.json` identificam o método e a condição. Use Comparar com para rodadas compatíveis.
3. O workspace padrão fica em `~/.local/state/minicdn/platform-wan`. As rodadas aparecem em `public/runs/`. Os clientes rápidos têm registros em `quick-runs/`. A exportação pelo portal fornece os dados para produzir a figura em outra ferramenta. [Campos e alinhamento dos eventos](instrumentation.md#exportação-e-correlação)

## Controles do novo player

Configurações, na barra inferior sobre o vídeo, volta a mostrar os seletores de publicação, fonte, modo e qualidade. Na barra superior, abra Teste rápido ou Estatísticas para nerds. Use o seletor de categoria do Teste rápido para editar os parâmetros e confira a condição confirmada junto ao retorno do executor. Use os comandos sobre o vídeo para pausar, retomar e buscar quando a sessão permitir. Encerrar sessão finaliza o registro e a entrega. Mova o mouse, toque o quadro ou navegue com Tab para revelar os comandos recolhidos. Tela cheia mantém os painéis no contêiner quando o navegador oferece suporte. Controles do navegador, em Configurações, permite usar a interface nativa em sessões compatíveis. [Prévia sem infraestrutura](interface.md#avaliar-o-player-sem-infraestrutura)

## Aparência do streaming na Etapa 5.1

Em telas estreitas use Menu para alcançar Avançado, Admin e os demais destinos. A configuração da sessão permanece no player. No celular, role dentro de Teste rápido ou Estatísticas para nerds para alcançar o restante dos controles. [Guia visual](interface.md#capturas-comparativas-da-etapa-51)

## Laboratório experimental com navegação dedicada

No desktop, escolha o roteiro à esquerda e revise a condição no centro. Veja a confirmação, os grupos, os eventos e as métricas na região Execução. No celular, abra o seletor de cenários e use Ver execução para acompanhar a etapa atual. Personalizado expõe grupos, importação, condições e limites existentes. [Antes e depois](interface.md#capturas-das-etapas-60-e-61)

## Leitura dos clientes virtuais

Em Clientes, acompanhe o rascunho em Planejada e a amostra da rodada em Rotas reportadas. Abra um grupo para consultar seus dados e ações. Abrir Laboratório leva à configuração. A faixa superior mostra o estado do Runner, a fase e a ação de cancelamento quando aplicável. A entrega HTTP separa o destino pedido e a identificação em respostas recentes. [Documentação da Etapa 6.2](interface.md#etapa-62---clientes-virtuais-e-distribuição-de-carga)

## Sequência de apresentação da interface

Mostre o caminho de vídeo em Infraestrutura e abra a inspeção de um Edge. Em Laboratório, apresente a configuração do cenário e, em Clientes, compare a distribuição planejada com a amostra da rodada. Abra Resultados para apontar métricas e usar Arquivos da execução. As capturas usam dados interceptados e podem apoiar a explicação com os serviços desligados. [Galeria para apresentação](interface.md#galeria-da-apresentação)

## Leitura dos indicadores

A presença no navegador e os clientes virtuais têm origens distintas. O Controller acompanha as sessões de reprodução e o gerador informa a distribuição da demanda HTTP. O número de clientes virtuais não representa espectadores que assistiram ao vídeo. Em modo automático adaptativo, a [rota pode mudar](controller.md#reavaliação-durante-a-reprodução) durante a sessão.

No perfil WAN direto autorizado, o Teste rápido também admite latência e limite de banda no caminho Cliente-Origin. O limite de banda incide no sentido de entrega. As permissões da [apresentação remota](../public/README.md) dependem do transporte e do acesso do operador.

## Guia rápido para apresentação em sala

1. Inicie a instalação já configurada. No Debian, na raiz do clone, rode ./start.sh e abra [o portal local](http://127.0.0.1:8090). Confira o catálogo e a disponibilidade em Infraestrutura. O primeiro build pode levar alguns minutos. As etapas de instalação e parada estão na [manual de instalação](instalacao.md#4-primeira-execução).
2. Explique os caminhos. Use **Arquitetura → Implantação completa → Sistema inteiro** e selecione caixas ou conexões. Ampliar ajuda no projetor. Compare com Infraestrutura, que usa amostras do Controller e do Runner. Para estudar com a plataforma desligada, abra a [prévia estática](../portal/static/architecture-preview.html) direto no navegador.
3. Escolha o modo de demonstração. Para uma sessão comum, escolha a publicação em Início, use Assistir agora, escolha a fonte, o modo e a qualidade e clique em Iniciar sessão. Para demonstrar ABR, escolha uma publicação adaptativa e Automática (ABR). Para observar a fila local, use o Edge pelo qual o player está recebendo o vídeo.
4. Prepare um recorte se precisar. Em Laboratório → Preparar aula, selecione publicação adaptativa, Edge e duração. Use Revisar plano. Confira a estimativa e, no perfil WAN, autorize a janela com a cota aprovada pela equipe. Preparar recorte envia a operação. Aguarde o término e procure o item em Recortes preparados. Escolha a qualidade e clique em Usar recorte para revalidar o cache. Use Reproduzir recorte somente quando habilitado. O cache pode expirar ou perder objetos. Se a revalidação falhar, confira a mensagem e prepare novamente quando autorizado.
5. Mostre telemetria e intervenção. Deixe Estatísticas para nerds e Teste rápido abertos juntos. Escolha uma categoria e aplique apenas o tratamento autorizado. Observe o estado confirmado, o buffer, a qualidade e a vazão. O buffer pode retardar os efeitos visíveis. Use Restaurar no painel ou Restaurar tudo e aguarde a confirmação.
6. Demonstre concorrência. Na categoria Clientes virtuais do Teste rápido, escolha o destino e a quantidade permitida pelo Runner. Infraestrutura acompanha a atividade desse contexto. Para grupos de uma rodada, monte ou revise o cenário no Laboratório e acompanhe Clientes, que distingue o plano das rotas observadas. Resultados abre métricas e arquivos existentes, inclusive de rodadas parciais ou com falha.
7. Encerre. Restaure os tratamentos e encerre os virtuais rápidos. Use Encerrar sessão no player. Se uma rodada do Laboratório estiver ativa e precisar ser interrompida, use Cancelar execução e aguarde o estado terminal e a restauração. Concluída a aula, ./stop.sh encerra a instalação local preservando os resultados.

A entrega comum depende de mídia publicada e conectividade com o Origin. Preparar aula e as intervenções dependem do perfil, do Runner e das autorizações aplicáveis. Para apresentação com a plataforma desligada, use a prévia estática e as [capturas da interface](https://github.com/MHorsford/minicdn-full/blob/main/docs/minicdn-2-0.md#galeria-final).
