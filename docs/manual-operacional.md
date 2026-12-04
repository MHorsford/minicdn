# Manual do integrante — Mini-CDN com o Origin da VPS

Este é o procedimento para instalar, usar e demonstrar a Mini-CDN a partir de uma máquina Windows. O Origin e o Media Manager já estão na VPS. Seu computador executa os dois Edges, o portal, o Controller, o gerador de clientes e o laboratório de rede. Você só precisa de acesso ao repositório privado `MHorsford/minicdn` e à Internet. O catálogo e a mídia são acessíveis por HTTPS. O uso da plataforma dispensa acesso SSH, conta Hostinger, credenciais administrativas da VPS, outro Origin e o repositório acadêmico.

## 1. Pré-requisitos

| Item | O que usar |
|---|---|
| Máquina | Processador x86-64 com SLAT, virtualização habilitada na BIOS/UEFI e pelo menos 8 GB de RAM, conforme os requisitos do Docker Desktop. Para demonstração, 16 GB de RAM e cerca de 20 GB livres dão margem para imagens, caches e resultados. Esses valores adicionais são recomendações operacionais. |
| Sistema | Windows 11 64 bits em versão suportada pelo Docker Desktop, WSL2 atualizado e distribuição Debian. |
| Contêineres | Docker Desktop usando o backend WSL2 e Linux containers, com integração ao Debian. O Docker Compose vem com o Desktop. |
| Navegador | Chrome ou outro Chromium recente com suporte a HLS.js por Media Source Extensions e decodificação H.264/AAC. O Chrome é a referência das validações do projeto. |
| Acesso | Convite aceito no GitHub para o repositório privado. Internet para baixar dependências, consultar o catálogo e obter segmentos da VPS. |

Consulte os requisitos atualizados de versões do Windows e WSL. [Microsoft WSL](https://learn.microsoft.com/pt-br/windows/wsl/install) · [Docker Desktop no Windows](https://docs.docker.com/desktop/setup/install/windows-install/)

## 2. Instalar o Debian e integrar o Docker

Abra o **PowerShell como administrador** e execute. Reinicie o Windows se solicitado.

~~~powershell
wsl --install -d Debian
wsl --update
wsl --list --verbose
~~~

Abra Debian pelo menu Iniciar ou com `wsl -d Debian` e crie o seu usuário quando o Debian pedir. Na listagem do PowerShell, Debian deve aparecer com **VERSION 2**. Caso apareça 1, converta em PowerShell com `wsl --set-version Debian 2`.

Instale o [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), abra o aplicativo e espere o motor ficar pronto. Em **Settings → General**, use **Use the WSL 2 based engine**. Em **Settings → Resources → WSL Integration**, habilite **Debian** e aplique. Se a integração estiver ausente, confira se o Desktop está no modo Linux containers. [Integração WSL2 do Docker Desktop](https://docs.docker.com/desktop/features/wsl/)

Os comandos seguintes são no **terminal Debian**.

~~~bash
sudo apt update
sudo apt install -y git gh python3 curl ca-certificates coreutils util-linux iproute2
python3 --version
docker version
docker compose version
docker info --format '{{.OSType}} {{.Architecture}}'
test -S /var/run/docker.sock && echo "Socket Docker disponível"
~~~

O Docker deve responder com cliente e servidor, em Linux e arquitetura x86-64. O Python do Debian executa o Runner. FFmpeg, Nginx, as dependências Python do portal e gerador e o HLS.js são fornecidos pelas imagens ou baixados no build. O executor prepara os auxiliares locais do NetEm. O portal não recebe o socket Docker. Evite instalar um segundo Docker Engine dentro do Debian.

## 3. Clonar e conferir o Origin

Use sua própria conta GitHub. O exemplo autentica Git por HTTPS com a CLI oficial e não depende de chave SSH. Se o Git no Debian já estiver autenticado no GitHub, vá direto ao clone. Se o navegador não abrir durante a autenticação, use o endereço indicado no terminal.

~~~bash
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/MHorsford/minicdn.git
cd minicdn
git status --short --branch
grep '^EDGE_UPSTREAM=' .env.edges
~~~

Faça o clone no filesystem Linux, como `~/projects`. O `.env.edges` versionado já aponta para o Origin HTTPS da equipe. Preserve esse valor e a porta padrão para usar as políticas CORS e os endpoints locais validados. O perfil integrado não exige criar um `.env` com senhas. A autenticação do GitHub permanece na sua conta. [Autenticação da CLI do GitHub](https://cli.github.com/manual/gh_auth_login)

## 4. Iniciar, verificar e encerrar

Na raiz do clone, rode os scripts versionados. O primeiro build pode levar alguns minutos.

~~~bash
cd ~/projects/minicdn
./start.sh
~~~

Abra [http://127.0.0.1:8090](http://127.0.0.1:8090). A mensagem do comando indica que o Runner detectou a plataforma disponível. Confira no navegador se o catálogo lista mídias e inicie por **Edge 01**. Em outra sessão, teste **Edge 02**. Use **Infraestrutura CDN** para verificar processo, entrega, idade das amostras e os servidores em uso.

~~~bash
curl -fsS http://127.0.0.1:8090/healthz
curl -fsS http://127.0.0.1:47181/healthz
curl -fsS http://127.0.0.1:47182/healthz
docker ps --filter 'name=minicdn-experiment-' --format '{{.Names}} {{.Status}}'
~~~

O portal usa 8090. Os Edges integrados recebem tráfego local nas portas 47181 e 47182. O projeto também reserva 47080 e 47089 para serviços do laboratório. Essas portas são em loopback. As bridges Docker internas usam sub-redes próprias e o script verifica sobreposição antes de iniciar.

Pare a plataforma na raiz do clone. O Runner cancela tarefas locais, restaura tratamentos, encerra seus contêineres e mantém caches e resultados. A VPS continua disponível.

~~~bash
./stop.sh
~~~

Para atualizar depois que a equipe anunciar uma revisão, execute `./stop.sh`, `git pull --ff-only` e `./start.sh`. Ambos os atalhos já vêm executáveis no clone Linux e chamam `scripts/platform.sh`. Em uma instalação anterior com atalhos locais, compare-os com os da nova revisão se o Git recusar a atualização. Preserve uma cópia de qualquer personalização antes de liberar os dois caminhos para o Git.

## 5. Streaming e todos os painéis rápidos

Em **Streaming**, escolha uma mídia publicada. Para ABR, escolha uma publicação adaptativa e **Automática (ABR)** em **Qualidade HLS**. O seletor **Fonte do vídeo** define **Origin direto**, **Edge 01**, **Edge 02** ou **Seleção automática de servidor**. O modo **Experimental** controla o cache HTTP do navegador quando a fonte confirma a política. A entrega normal do catálogo e do vídeo dispensa abrir janela WAN. Veja a fonte real e a política em **Servidor conectado**.

Os ícones ficam à direita do player. Passe o mouse para ler o nome. Use **Restaurar** para retirar a intervenção daquele painel. Há um perfil NetEm rápido ativo por vez. Aguarde a confirmação do executor antes de abrir outra intervenção, especialmente se o tratamento anterior ainda precisar ser restaurado.

| Painel | Procedimento |
|---|---|
| **Eficiência do cache** | Escolha mídia e representação, encerre o vídeo e os virtuais, selecione um Edge e clique em **Solicitar / repetir**. Autorize a janela WAN quando solicitada e repita o comando. O Runner pede o mesmo primeiro segmento duas vezes numa zona isolada. No teste válido, espere MISS seguido de HIT. |
| **Streaming adaptativo** | Com o vídeo tocando por um Edge em qualidade automática, aplique uma banda, como 2 Mb/s, e observe buffer, qualidade e bitrate. Use **Livre** e **Aplicar banda**, ou **Restaurar**, para voltar à condição normal. Para comparar com qualidade fixa, repita com a mesma mídia, Edge e perfil. O tempo de reação varia com o buffer e o conteúdo. |
| **Largura de banda** | Selecione **Entrega do player atual** ou o enlace Cliente–Edge desejado. Defina a banda agregada e aplique. Para compartilhar a fila, adicione virtuais no mesmo Edge do player. Use vazão e QoE observadas para interpretar o efeito. |
| **Latência** | Escolha Cliente–Edge, atraso adicional e sentido. Um exemplo curto usa 50 ms. Em **Ida e volta**, o valor é por sentido. Confira a confirmação do executor e compare a duração das respostas com a condição livre. |
| **Jitter** | Escolha Cliente–Edge e mantenha o atraso base constante entre os ensaios. Compare 50 ms com 0 e com 10 ms de jitter, por exemplo. Observe a dispersão dos tempos HTTP e mantenha a perda em zero nesse contraste. |
| **Perda de pacotes** | Escolha Cliente–Edge, aplique uma porcentagem pequena, como 1%, e compare com baseline. Observe tempos, erros e interrupções. A perda configurada é de pacotes e o TCP pode recuperar os dados. |
| **Clientes virtuais** | Com a mídia selecionada, escolha **Edge 01**, **Edge 02** ou **Automático** e a política desejada. **+** adiciona, **−** retira e **Restaurar** cancela todos. Leia os ativos e as rotas em **Infraestrutura CDN**. O padrão é até quatro virtuais e 120 s de demanda. Os MISS dos virtuais ficam sujeitos ao orçamento da janela, com tetos padrão de 32 tentativas e 48 MiB em 12 min. Para trocar destino ou política, encerre o grupo atual e abra outro. |
| **Balanceamento** | Escolha a política para as próximas sessões e, se quiser, aplique atraso em um Edge. Para comparar rotas, crie novas sessões em modo automático e veja a decisão e a distribuição em **Infraestrutura CDN**. Uma sessão em andamento mantém sua rota até ocorrer uma reatribuição confirmada. |
| **Disponibilidade** | Clique em **Atualizar estado** e confira o estado do Nginx. **Infraestrutura CDN** também mostra observações da entrega. |
| **Restaurar tudo** | Cancela os virtuais rápidos e retira os perfis de rede. O player pode continuar tocando. Para encerrar também o player, use **Encerrar** em Streaming. |

No modo de entrega HTTPS cotidiano, a emulação rápida atua nos enlaces locais Cliente–Edge. Para observar o efeito no próprio vídeo, aplique no Edge que o player está usando. Os enlaces Edge–Origin em rodadas WAN atuam na perna local até o gateway. O caminho direto do navegador à VPS está fora das filas dos Edges. [Caminhos e cotas](wan-integration.md)

## 6. Rodadas reproduzíveis, métricas e exportação

Para uma demonstração rápida de cache, o par MISS/HIT acima é suficiente. Para incluir Origin, abra **Avançado → Laboratório experimental → Eficiência do cache**. Selecione **A · Origin direto**, mantenha mídia e representação, use **Revisar plano**, autorize a janela se for necessário e clique em **Executar condição**. O Origin da condição A fica sem Edge e usa o gateway experimental no perfil WAN. Os tempos podem incluir espera de admissão. O acesso cotidiano em Streaming usa HTTPS direto.

O roteiro guiado também oferece **B · Edge sem cache**, **C · Cache inicialmente frio** e **D · Cache aquecido**. Rode uma condição por vez com a mesma mídia, representação, carga e limites. Use **Preparar próxima condição** quando disponível. O laboratório tem rodadas de latência, banda, jitter/perda, ABR e roteamento em **Avançado**. Para o roteiro ABR com recorte reutilizável, revise a estimativa de aquecimento, aguarde a confirmação de cache e abra **Reproduzir recorte**. Encurte o recorte para reduzir o custo. O aquecimento inclui todas as variantes da publicação, inclusive na comparação com qualidade fixa. A janela experimental limita consultas WAN, inclusive preparação. Use a cota autorizada pela equipe. [Operação do laboratório](experiment-lab.md#roteiros-guiados-no-portal-integrado)

| Métrica | Como interpretar |
|---|---|
| TTFB e tempo total | TTFB é a medida até o início da resposta, conforme o instrumento. Tempo total vai até o fim da transferência. Confira a fonte de cada série. Compare o mesmo segmento e representação usando caminho e SHA-256. |
| HIT, MISS e taxa de acerto | HIT indica entrega pelo cache do Edge. MISS indica que faltava o objeto. A taxa de acerto usa requisições com estado elegível. Consultas ao Origin e bytes precisam de observação separada. |
| Vazão, banda e bitrate | Vazão é a taxa medida de entrega. Banda NetEm é um teto agregado. Bitrate reproduzido descreve o conteúdo apresentado. |
| Buffer, startup e interrupções | Buffer é a duração contínua de vídeo já disponível. Startup é o tempo até o início da reprodução. Interrupções e sua duração descrevem esgotamento durante a sessão. |
| Qualidade e decisões | Leia a qualidade efetivamente apresentada e o motivo da escolha do Edge. O ABR decide qualidade. O Controller decide servidor. Os virtuais medem HTTP e a QoE vem do player real. |

1. Em **Streaming**, role até **Séries da sessão** para ver buffer, vazão de segmentos e bitrate. As linhas tracejadas indicam intervenções e decisões registradas. Aguarde a marca da última intervenção antes de exportar. Expanda **Histórico da sessão** e clique em **Exportar JSON** antes de fechar ou recarregar a página.
2. Em **Resultados**, selecione a execução. Abra **Recursos, diagnósticos e arquivos da execução** e baixe `r1 · requests.csv`, `requests.json`, `network.json`, `events.json` ou `routing.json` quando tiverem sido produzidos. `scenario.json` e `manifest.json` identificam o método e a condição. Use **Comparar com** para rodadas compatíveis.
3. O workspace padrão fica em `~/.local/state/minicdn/platform-wan`. As rodadas aparecem em `public/runs/`. Os clientes rápidos têm registros em `quick-runs/`. A exportação pelo portal fornece os dados para produzir a figura em outra ferramenta. [Campos e alinhamento dos eventos](instrumentation.md#exportação-e-correlação)

## 7. Problemas comuns

| Sintoma | O que conferir |
|---|---|
| Docker não responde ou socket ausente | Abra Docker Desktop, confirme Linux containers, backend WSL2 e integração Debian. Abra outro terminal Debian e execute `docker version`. |
| GitHub retorna 401, 403 ou repositório não encontrado | Confira se o convite foi aceito e se `gh auth status --hostname github.com` mostra a conta autorizada. |
| O build demora ou falha no download | Confira Internet, espaço em disco e Docker Desktop. Veja o log do Runner. O primeiro build baixa imagens e dependências. O Runner captura o progresso detalhado do Compose. No terminal, o atalho informa prontidão ou mostra o final do log em caso de falha. |
| O portal não abre ou uma porta está ocupada | Confira o log. Verifique o serviço que ocupa a porta com `ss -ltn`. Preserve a porta 8090 para o uso com a VPS. Se o Runner estiver ausente e seus contêineres estiverem ativos, use **start** para recuperar e depois **stop** se precisar parar. |
| Rede em uso ou sub-rede em conflito | Veja `docker network ls` e `docker ps`. Encerre outra instância sua com o script correspondente. Preserve redes e volumes de outros projetos. |
| Não há vídeos ou o player falha | Confira o Origin de `.env.edges`, o estado da conexão HTTPS e o catálogo. Teste o Origin e os Edges separadamente. Se uma fonte informar que a política de cache experimental não foi confirmada, selecione **Normal** para uso comum. |
| O controle de rede está indisponível | Confira a prontidão do Runner e o log dos auxiliares. No uso WAN normal, toque por um Edge e escolha o enlace Cliente–Edge. |
| O **+** para em quatro ou a rota não muda | O padrão WAN limita a quatro virtuais. Confira o contador, cancele o grupo antes de trocar rota ou política e veja se o orçamento ou prazo se esgotou. |
| O teste de cache ou o aquecimento interrompe | Encerre a reprodução e os virtuais antes da rodada e confira o saldo da janela. No ABR guiado, revise o custo e reduza o recorte quando necessário. Se a janela aberta perder o saldo, aguarde o fim indicado pelo painel antes de autorizar outra. Preserve falhas e tamanhos no relatório. |
| Não aparece gráfico ou arquivo de uma métrica | Verifique se a rodada coletou aquele dado. A interface marca amostras indisponíveis. Sessões comuns do player são exportadas pelo próprio Streaming. |

~~~bash
tail -n 60 "$HOME/.local/state/minicdn/platform-wan/runner.log"
df -h "$HOME"
~~~
