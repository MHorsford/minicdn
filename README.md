# Mini-CDN

Projeto da disciplina Redes Multimídia (EN05228), FACOMP/UFPA, Tema 11.

A Mini-CDN permite estudar como o cache, a escolha do servidor e as condições de rede afetam a entrega de vídeo sob demanda. O portal reúne catálogo, player HLS, métricas de reprodução e um laboratório com clientes HTTP virtuais.

<!-- Inserir a captura real da página inicial removendo este comentário e as marcas que envolvem a imagem.
![Página inicial e catálogo da Mini-CDN](docs/images/interface.png)
-->

## Como o vídeo chega ao player

No Origin, o Media Manager recebe o vídeo, registra os dados no SQLite e coordena o processamento com FFmpeg. O Nginx serve as listas de reprodução e os segmentos HLS. A publicação admite qualidade fixa ou múltiplas representações para adaptação de bitrate (ABR).

Na instalação integrada, o Origin fica na VPS e dois servidores Nginx (Edges) mantêm caches locais. O usuário pode escolher o Edge ou delegar a seleção ao Controller. Em sessões automáticas com política adaptativa, o Controller pode rever a rota durante a reprodução. O player solicita o vídeo diretamente ao servidor selecionado.

<!-- Inserir o diagrama da implantação real.
![Origin, Edges, Controller e player](docs/images/arquitetura.png)
-->

Em um HIT, o Edge entrega o objeto válido do cache. Em um MISS, busca o objeto no Origin por HTTPS. O player usa HLS.js e permite acompanhar a qualidade selecionada, o buffer e os tempos de reprodução.

<!-- Inserir a captura real do player com as métricas abertas.
![Player e métricas de reprodução](docs/images/player.png)
-->

## Instalação e uso

O ambiente de referência usa Debian 12 ou 13 no WSL2, Docker Desktop com integração WSL, Docker Compose 2.33.1 ou superior, Buildx, Git e Python 3.11 ou superior. A primeira instalação requer acesso à Internet e o endereço HTTPS autorizado do Origin. O [guia de instalação](docs/instalacao.md) detalha os requisitos, as alternativas de instalação e a solução de problemas.

Os endereços de infraestrutura foram substituídos por exemplos. Para reproduzir a instalação da equipe, consulte a [tabela de endereços](docs/instalacao.md#endereços-da-infraestrutura) antes de executar o instalador.

Clonagem no terminal Linux

~~~bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/MHorsford/minicdn.git
cd minicdn
~~~

Após configurar os endereços na cópia privada, execute na raiz do projeto

~~~bash
./install.sh
./start.sh
~~~

O instalador grava o endereço informado em `.env.edges`. Abra o [portal local](http://127.0.0.1:8090), selecione um vídeo em Início e clique em Assistir agora. Escolha o servidor e clique em Iniciar sessão.

Use `./stop.sh` para encerrar os serviços preservando os dados e `./start.sh` para reiniciá-los. O comando `./doctor.sh` verifica a instalação local. A opção `./doctor.sh --origin` consulta a saúde do servidor remoto.

## Ambiente experimental e limites

O Experiment Runner coordena o gerador de clientes e a emulação de rede com NetEm. As campanhas distinguem o tempo de resposta HTTP do tempo até o início da reprodução no navegador. Um cliente virtual solicita objetos HLS, mas não decodifica vídeo.

<!-- Inserir a captura real do laboratório com a topologia e o cenário usado.
![Laboratório experimental da Mini-CDN](docs/images/ambiente-experimental.png)
-->

Os Edges compartilham processador, disco e rede no mesmo computador. A [campanha local](docs/benchmark-report.md), os [ensaios de rede](docs/network-campaign.md) e a [validação WAN](docs/wan-validation.md) têm condições distintas. A reprodução integrada depende da disponibilidade do Origin e de mídia publicada. As métricas técnicas não medem a opinião dos espectadores.

## Organização do repositório

| Diretório | Conteúdo |
|---|---|
| `media-manager/` e `origin/` | Aplicação Python, processamento e entrega HLS |
| `edges/` | Configuração dos caches Nginx |
| `portal/` | Interface HTML, CSS e JavaScript, API FastAPI e Controller |
| `generator/`, `scenarios/` e `scripts/` | Clientes HTTP, cenários e operação do laboratório |
| `public/` | [Gateway de apresentação remota](public/README.md) |
| `tests/` e `docs/` | Testes, documentação técnica e resultados |

Os protocolos de [tempo de início](docs/tempo-de-inicio.md) e [adaptação de qualidade na W2](docs/adaptive-hls.md#protocolo-w2) detalham as medições complementares. O [índice das campanhas](docs/implementation.md#arquivos-das-campanhas-complementares) identifica os pilotos e as execuções W6+. O [manual operacional](docs/manual-operacional.md) descreve os controles do portal. A [arquitetura](docs/architecture.md) e o [guia de implementação](docs/implementation.md) detalham os componentes. A [prévia da arquitetura](portal/static/architecture-preview.html) pode ser aberta localmente sem iniciar a plataforma. O [acervo acadêmico](https://github.com/MHorsford/minicdn-full) reúne as evidências experimentais.
