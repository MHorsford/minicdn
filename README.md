# Mini-CDN experimental

Plataforma do Tema 11 de Redes Multimídia (EN05228), FACOMP/UFPA. Permite observar como cache, condições de rede e seleção de Edge afetam a distribuição de vídeo HLS sob demanda e a experiência de reprodução.

> **Vai instalar ou demonstrar a plataforma?** Siga o [manual operacional do integrante](docs/manual-operacional.md). Ele cobre a instalação no Windows, os experimentos, a exportação e os problemas comuns.

## Arquitetura

A aba **Arquitetura** apresenta os fluxos e componentes do sistema. A [prévia estática](portal/static/architecture-preview.html) pode ser aberta em um navegador a partir do checkout, com a plataforma desligada.

O Origin e o Media Manager já estão na VPS da equipe. No computador do integrante, o Docker Compose executa dois Edges Nginx com caches independentes, o portal com CDN Controller e os componentes do laboratório. No uso cotidiano, o navegador consulta o catálogo por HTTPS e reproduz pelo Origin ou por um Edge. Cada Edge também acessa o Origin por HTTPS. O Runner e o NetEm coordenam os experimentos no ambiente local.

O Media Manager usa FastAPI, FFmpeg e SQLite para publicação. O portal usa FastAPI e HLS.js. Nginx entrega os objetos HLS, o gerador Python executa os clientes virtuais e o NetEm aplica as condições locais de rede. [Arquitetura e diagramas](docs/architecture.md#integração-operacional-054)

## Requisitos e início rápido

Use Windows com virtualização habilitada, WSL2 com Debian, Docker Desktop integrado ao Debian, Git, Python 3 e um navegador Chromium. Você precisa de acesso a este repositório privado no GitHub e de acesso à Internet. O integrante usa o Origin existente com o endereço HTTPS já configurado em `.env.edges`. Esse fluxo dispensa VPS própria, Origin local, SSH, credenciais administrativas e acesso ao repositório acadêmico.

Com os [pré-requisitos instalados](docs/manual-operacional.md#2-instalar-o-debian-e-integrar-o-docker) e o [Git autenticado](docs/manual-operacional.md#3-clonar-e-conferir-o-origin), execute no Debian.

~~~bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/MHorsford/minicdn.git
cd minicdn
./start.sh
~~~

Abra o [portal em 127.0.0.1:8090](http://127.0.0.1:8090), escolha uma mídia e reproduza pelo Edge 01. O primeiro build pode levar alguns minutos. Consulte a [verificação dos serviços e solução de problemas](docs/manual-operacional.md#7-problemas-comuns) se a inicialização falhar.

Encerre pelo mesmo diretório.

~~~bash
./stop.sh
~~~

A parada cancela as tarefas locais, restaura as filas de rede e preserva caches e resultados. Os atalhos chamam `scripts/platform.sh`.

## Experimentos disponíveis

- **Cache** — compare MISS e HIT do mesmo segmento em cache isolado. Em Avançado, execute as condições Origin, sem cache, cache frio e cache quente.
- **Streaming adaptativo (ABR)** — varie a banda, compare qualidade automática e fixa, acompanhe resolução, bitrate, buffer e interrupções.
- **Rede** — aplique banda, latência, jitter ou perda a um enlace local e acompanhe as métricas medidas.
- **Clientes e roteamento** — adicione consumidores virtuais, observe a distribuição entre os Edges e compare as políticas. O painel de disponibilidade observa o estado dos serviços.
- **Resultados** — consulte as rodadas persistidas e exporte os dados. [Painéis rápidos](docs/manual-operacional.md#5-streaming-e-todos-os-painéis-rápidos) · [Métricas e exportação](docs/manual-operacional.md#6-rodadas-reproduzíveis-métricas-e-exportação)

O streaming cotidiano está disponível sem janela WAN. O portal solicita autorização quando um experimento precisa usar o orçamento de acesso ao Origin.

## Documentação técnica

- [Implementação por componente](docs/implementation.md) · [Decisões de arquitetura](docs/decisions.md)
- [Caminhos de entrega, cotas e modo Experimental](docs/wan-integration.md) · [Roteiros do laboratório](docs/experiment-lab.md#roteiros-guiados-no-portal-integrado)
- [Instrumentação e correlação do JSON](docs/instrumentation.md) · [Registro de validações](docs/validation.md)

### Desenvolvimento e administração

A [fixture isolada](docs/operations.md#fixture-local-para-desenvolvimento-e-regressões) é para desenvolvimento e regressões. A [implantação na VPS](docs/deployment-vps.md) e os [controles de segurança](docs/security.md) destinam-se aos administradores da infraestrutura.
