# Instalar, diagnosticar e atualizar a MiniCDN 2.0

## 1. Requisitos

- Windows com virtualização habilitada e WSL2. O perfil de referência é Debian 12 ou 13 x86-64. Ubuntu com Python 3.11 ou posterior pode usar o mesmo caminho com Docker Desktop, mas a validação de distribuição foi feita no Debian.
- Docker Desktop com backend WSL2 e integração da distribuição, ou Docker Engine nativo com socket local no Debian WSL2. O Runner usa `/var/run/docker.sock`. Compose precisa aceitar `gw_priority`, disponível a partir de 2.33.1, e o primeiro build usa Buildx. Escolha um motor por distribuição. [Integração WSL2](https://docs.docker.com/desktop/features/wsl/) · [Referência do Compose](https://docs.docker.com/reference/compose-file/services/#gw_priority)
- Git, Python 3.11 ou superior, Bash, util-linux, coreutils e iproute2 no Linux. Nginx, bibliotecas Python do portal e gerador e HLS.js vêm na preparação das imagens. O perfil de operação dispensa Node.js, pip no host e ferramentas de geração de evidências.
- Acesso ao repositório, Internet para o primeiro build e conectividade com o Origin HTTPS da equipe. Reserve espaço para imagens e caches. Em Docker Desktop, confira também o espaço do disco virtual. Um navegador atualizado é suficiente para a interface.
- A porta padrão do portal é TCP 8090. As portas 47080, 47081, 47089, 47181 e 47182 são reservadas em loopback. A porta 47081 atende ao caminho TLS direto sem cache. As bridges 10.229.44.0/28 e 10.229.45.0/29 precisam ficar livres de sobreposição.

## 2. Preparar o Windows e o WSL

No PowerShell do Windows, verifique o ambiente.

~~~powershell
wsl --status
wsl --list --verbose
~~~

Se ainda precisar instalar Debian, execute `wsl --install -d Debian` no PowerShell como administrador. Reinicie se solicitado, abra Debian e crie o usuário Linux. Se a lista mostrar Debian em WSL 1, use `wsl --set-version Debian 2`. [Instalação do WSL](https://learn.microsoft.com/pt-br/windows/wsl/install) · [Comandos do WSL](https://learn.microsoft.com/pt-br/windows/wsl/basic-commands)

Instale o [Docker Desktop para Windows](https://docs.docker.com/desktop/setup/install/windows-install/). Abra o Desktop, selecione contêineres Linux, habilite o backend WSL2 e ative **Settings → Resources → WSL Integration → Debian**. No terminal Debian, confira.

~~~bash
docker version
docker compose version
docker buildx version
~~~

Se preferir Docker Engine nativo, use Debian 12/13 em WSL2 com systemd e deixe a integração Desktop desligada para essa distribuição. Após clonar o projeto, `./install.sh --install-engine` oferece instalação pelo APT oficial, com confirmação explícita para habilitar o serviço e ajustar o acesso. O instalador não substitui um Docker detectado. Se for necessário ativar systemd, siga o procedimento do WSL e reabra a distribuição. Após entrar no grupo `docker`, abra uma nova sessão. Esse grupo tem privilégios equivalentes aos de root sobre o motor. [Docker Engine no Debian](https://docs.docker.com/engine/install/debian/) · [Permissões do Docker](https://docs.docker.com/engine/install/linux-postinstall/) · [Systemd no WSL](https://learn.microsoft.com/windows/wsl/systemd)

## 3. Clonar e instalar

No terminal Linux, instale Git se estiver ausente. Se o GitHub solicitar autenticação, use sua conta autorizada e o mecanismo de credenciais Git configurado. Guarde tokens fora da URL do repositório, dos logs e do checkout.

~~~bash
sudo apt-get update
sudo apt-get install git
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/MHorsford/minicdn.git
cd minicdn
~~~

Antes da instalação, confira os [endereços da infraestrutura](#endereços-da-infraestrutura). Na raiz do projeto, execute

~~~bash
./install.sh
~~~

Prefira o filesystem Linux do WSL, como `~/projects`. O instalador pede o endereço HTTPS autorizado pela equipe, sem credenciais, porta, barra final ou caminho. Ele cria `.env.edges` local e o preserva nas próximas execuções. Para execução sem prompt, use `./install.sh --origin https://SEU-ORIGIN`, substituindo pelo endereço real em minúsculas. Se o ambiente não tiver as ferramentas de operação, execute `./install.sh --install-deps`. A instalação não cria a infraestrutura Docker do projeto.

`MINICDN_WAN_ORIGIN` pode fornecer o endereço por ambiente. `MINICDN_WORKSPACE` seleciona um workspace alternativo. O padrão é `~/.local/state/minicdn/platform-wan`. `MINICDN_PORTAL_PORT` é registrado na criação do workspace. Prefira 8090, usada também pelas regras CORS e URLs documentadas do perfil integrado. O mesmo workspace deve manter o Origin e a porta usados na criação.

### Endereços da infraestrutura

A distribuição usa nomes reservados e um IPv4 de documentação. Em uma cópia privada, antes da preparação das imagens, substitua apenas os literais abaixo pelos valores autorizados da mesma instalação. Preserve esquema, portas, caminhos e aspas. Os exemplos não são servidores acessíveis.

| Literal | Onde repor | Finalidade |
|---|---|---|
| `admin.example.invalid` | `portal/index.html` | Atalho do painel administrativo |
| `minicdn.example.invalid` | `public/gateway.py`, `portal/static/portal.mjs` | URL da apresentação e compatibilidade com a porta 18443 |
| `origin.example.invalid` | `edges/15-edge.envsh`, `portal/lab/api.py`, `public/gateway_config.py`, `scripts/experiment.py`, `scripts/experiment_quick.py`, `scripts/wan_gateway.py` | Nome HTTPS usado na seleção do caminho WAN e nas verificações de acesso |
| `192.0.2.10` | `edges/15-edge.envsh`, `scripts/wan_gateway.py` | IPv4 do mesmo Origin para as conexões diretas previstas no perfil rápido |
| `example\.invalid` e `192\.0\.2\.10` | `scripts/network_campaign/collect.py` | Domínio base e IPv4 no filtro de dados privados. Cada ponto literal exige a barra invertida na expressão regular. |

O endereço passado ao instalador deve coincidir com o Origin autorizado. Alterar apenas `.env.edges` deixa inalteradas as comparações literais no Runner, no gateway e na interface. Uma substituição global também atingiria exemplos e testes independentes. Mantenha os valores restaurados fora dos commits, assim como os certificados, as chaves e os arquivos de sessão.

## 4. Primeira execução

~~~bash
./doctor.sh
./start.sh
~~~

Na primeira execução, o Runner cria o workspace, prepara redes e armazenamento, constrói as imagens necessárias e inicia o portal e os serviços locais. Aguarde a mensagem com a URL. Nas próximas execuções, as imagens existentes são reutilizadas quando os insumos de build continuam iguais. Depois de parar, `./start.sh --rebuild` é o caminho explícito se precisar reconstruir. A inicialização não dispara reprodução, campanhas, concorrência ou intervenções.

Abra [http://127.0.0.1:8090](http://127.0.0.1:8090). Em Infraestrutura, confira o Runner, processo e entrega dos Edges. Em Início, abra uma publicação, clique em Assistir agora, confira a fonte e use Iniciar sessão. Para encerrar, use Encerrar sessão e `./stop.sh`. Se iniciou uma rodada, aguarde o fim ou cancele explicitamente e confirme a restauração antes de sair.

## 5. Uso cotidiano

Início abre a biblioteca. O Player seleciona fonte, modo e qualidade. Estatísticas para nerds mostra métricas e histórico da sessão, que podem ser exportados. Teste rápido mantém as categorias existentes e a ação Restaurar. Laboratório configura e acompanha rodadas, Clientes diferencia plano e associação observada, e Infraestrutura apresenta topologia e saúde. Resultados oferece métricas e arquivos originais. Arquitetura dispõe também de [prévia offline](../portal/static/architecture-preview.html). Avançado expõe as condições experimentais existentes. Preparar aula revisa e prepara um recorte quando autorizado. [Manual operacional](manual-operacional.md)

## 6. Atualizar uma instalação existente

A atualização abaixo exige histórico compartilhado. Para uma instalação anterior à consolidação, preserve o diretório antigo, os resultados e a configuração privada. Use um clone em outro diretório e confira os endereços antes de reutilizar o workspace. O comando `git pull --ff-only` não une históricos independentes.

Para clones da mesma linha de histórico, use o mesmo diretório, motor e workspace. O Git atualiza os arquivos do projeto. Os resultados, caches e volumes ficam no armazenamento da instalação.

~~~bash
cd ~/projects/minicdn
./stop.sh
git status --short
git diff -- .env.edges
~~~

Revise o diff da configuração localmente, pois ele pode mostrar o endereço do Origin. Antes da primeira atualização para esta distribuição, salve a configuração antiga fora do Git. Use o backup também se quiser conferir uma configuração personalizada.

~~~bash
if [ -f .env.edges ]; then
    backup=$(mktemp "$HOME/minicdn.env.edges.XXXXXX")
    cp .env.edges "$backup"
    printf 'Configuração anterior guardada em %s\n' "$backup"
fi
~~~

Se a versão antiga ainda rastrear `.env.edges` e seu único conflito for uma personalização desse arquivo, confira o backup. Só então restaure a cópia versionada desse arquivo antes de atualizar, para que o Git possa aplicar a remoção do arquivo versionado. Se houver outras mudanças, preserve-as em um commit local ou outro backup antes de prosseguir. Se `git pull --ff-only` recusar a atualização, mantenha seus dados e resolva a divergência com a equipe.

Somente se o arquivo ainda rastreado tiver mudanças que o Git precisa reaplicar, e após conferir o backup, execute `git restore --source=HEAD -- .env.edges`. Depois, faça a atualização no mesmo terminal.

~~~bash
if git pull --ff-only; then
    if [ ! -e .env.edges ] && [ -n "${backup:-}" ] && [ -f "$backup" ]; then
        cp -- "$backup" .env.edges
    fi
    ./install.sh && ./start.sh
fi
~~~

O comando `git restore` acima não é necessário em clones atuais ou quando o arquivo antigo não tinha modificações. Após a migração, `.env.edges` é local e fica ignorado pelo Git. Para preservar evidências ou personalizações fora do workspace, faça cópia desses arquivos antes de conciliar a branch. O procedimento padrão não recria o workspace e não remove volumes.

### Atualização para exibir as capas do Origin

Em clones com histórico compartilhado e sem alterações locais conflitantes, encerre as sessões ativas antes de atualizar a imagem do portal.

~~~bash
cd ~/projects/minicdn
./stop.sh && git pull --ff-only origin main && ./start.sh --rebuild
~~~

A reconstrução aplica o HTML, o JavaScript e o CSS incorporados à imagem do portal.
Use o mesmo workspace e preserve seu `.env.edges`. Após a confirmação do Runner,
abra [o portal local](http://127.0.0.1:8090) e confira as capas em Início.
Se o catálogo estiver indisponível, rode `./doctor.sh --origin` no próprio computador.
O portal precisa alcançar o Origin por HTTPS.

## 7. Solução de problemas

Comece por `./doctor.sh`. A saída padrão omite o endereço do Origin, valores de ambiente e credenciais. Revise qualquer log manual antes de compartilhá-lo. `./doctor.sh --origin` é opcional e faz somente `GET /healthz` com TLS, sem buscar mídia.

| Sintoma | Diagnóstico | Correção |
|---|---|---|
| `docker: command not found` | No Linux, `command -v docker` | Habilite a integração da distribuição no Desktop ou use o modo nativo documentado. Se a alteração exigir novo ambiente, feche e reabra o terminal |
| Daemon ou socket indisponível | `docker --host unix:///var/run/docker.sock version` | Abra o Desktop e confira backend e integração. No motor nativo, confira `systemctl status docker`. Contextos remotos não substituem o socket do Runner |
| Permissão negada | `id -nG` e o diagnóstico do socket | No motor nativo, confirme a inclusão no grupo autorizado e abra nova sessão. No Desktop, reveja a integração. Preserve as permissões do socket |
| Compose/Buildx ausentes | `docker compose version` e `docker buildx version` | Atualize o Desktop ou os plugins oficiais do motor nativo. Verifique o suporte a `gw_priority` |
| Porta ocupada | `./doctor.sh`, `ss -ltn` e `docker ps`. Se necessário, confira `Get-NetTCPConnection` no PowerShell | Identifique o serviço responsável. Encerre somente o serviço que você administra ou use outro workspace e a configuração apropriada |
| Conflito de rede | `docker network ls` e `ip -4 route` | Confira outra instalação MiniCDN, redes Docker e VPN. Resolva a sobreposição com o responsável pela rede |
| Dependência Linux ausente | `./doctor.sh` | Use `./install.sh --install-deps` no Debian/Ubuntu |
| Runner indisponível | `./doctor.sh` e `tail -n 30 ~/.local/state/minicdn/platform-wan/runner.log` | Corrija o erro relatado. Se o portal abriu sem Runner, aguarde a confirmação de `start.sh` e verifique o workspace utilizado |
| Origin inacessível ou catálogo vazio | `./doctor.sh --origin`, navegador e aba Infraestrutura | Confira endereço, conexão, certificado e existência de publicação com a equipe |
| Player sem reprodução | Verifique fonte, entrega do Edge e a mensagem do player | Selecione uma publicação disponível, confirme a fonte e tente Normal para entrega comum quando a fonte não confirmar a política Experimental |
| Script sem execução ou erro `bash\r` | `git ls-files --eol '*.sh'` e `ls -l start.sh` | Abra no WSL, use LF e restaure a permissão com `chmod u+x start.sh stop.sh install.sh doctor.sh`. Em checkout antigo, preserve mudanças locais e use uma cópia atual com LF |
| Falha após atualização | `git status --short` e `./doctor.sh` | Preserve a configuração, confira o workspace e resolva conflitos antes de reiniciar |

A verificação usou um checkout descartável no Debian WSL2 disponível. A máquina do integrante ainda precisa passar pelo próprio diagnóstico.
