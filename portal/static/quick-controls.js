/* Componente visual independente. Sem chamadas de rede, resultados simulados ou acoplamento ao player. */
(function(global){
const names={abr:'Streaming adaptativo',band:'Largura de banda',lat:'Latência',jit:'Jitter',loss:'Perda de pacotes',clients:'Clientes virtuais',routing:'Balanceamento',cache:'Eficiência do cache',health:'Disponibilidade',reset:'Restaurar tudo'};
const range=(key,label,min,max,step,value,choices)=>`<label>${label}<span class="q-range"><input type="range" data-value="${key}" min="${min}" max="${max}" step="${step}" value="${value}" aria-label="${label}"><input type="number" data-number="${key}" min="${min}" max="${max}" step="${step}" value="${value}" aria-label="${label}, valor numérico"></span></label>${choices?`<div class="q-presets">${choices.map(([v,l])=>`<button type="button" data-preset="${key}" data-preset-value="${v}">${l}</button>`).join('')}</div>`:''}`;
const select=(key,label,opts)=>`<label>${label}<select data-value="${key}">${opts.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></label>`;
const link=()=>select('link','Enlace',[['player','Entrega do player atual'],['client-edge1','Cliente → Edge 01'],['client-edge2','Cliente → Edge 02'],['edge1-origin','Edge 01 ↔ Origin'],['edge2-origin','Edge 02 ↔ Origin'],['client-origin','Cliente ↔ Origin']]);
const band=()=>range('mbps','Banda (Mb/s; 0 = livre)',0,20,.5,0,[[0,'Livre'],[1,'1'],[1.5,'1,5'],[2,'2'],[5,'5']]);
const latency=()=>range('delay','Atraso adicional por sentido (ms)',0,500,10,0,[[50,'50 ms'],[100,'100 ms'],[200,'200 ms']]);
const sense=()=>select('direction','Sentido',[['both','Ida e volta'],['delivery','Entrega ao consumidor'],['request','Requisição']]);
const edge=()=>select('edge','Destino',[['auto','Automático'],['edge1','Edge 01'],['edge2','Edge 02'],['origin','Origin direto']]);
const policy=()=>select('policy','Política',[['adaptive','Adaptativa'],['latency','Menor latência'],['load','Menor carga'],['round-robin','Round Robin']]);
const count=()=>`<div class="q-count"><button data-count="-1" type="button" aria-label="Remover um cliente">−</button><strong data-count-view>0</strong><button data-count="1" type="button" aria-label="Adicionar um cliente">+</button></div><div class="q-stat"><div><small>Virtuais ativos</small><strong data-stat="virtual">—</strong></div><div><small>Player real</small><strong data-stat="real">—</strong></div><div><small>Total ativo</small><strong data-stat="total">—</strong></div></div><p class="q-help" data-stat="distribution">—</p><p class="q-help" data-stat="budget">—</p>`;
const bodies={abr:()=>['Altere a banda durante a reprodução. O ABR decide a qualidade.',band()+'<p class="q-help">Enlace: entrega do player atual.</p>','Aplicar banda'],band:()=>['Limite a capacidade do enlace selecionado.',link()+band(),'Aplicar banda'],lat:()=>['Aumente o atraso e observe os tempos de entrega.',link()+latency()+sense(),'Aplicar atraso'],jit:()=>['Varie o atraso sem mudar os demais fatores.',link()+range('delay','Atraso base (ms)',0,500,10,50)+range('jitter','Jitter (ms)',0,100,5,0,[[10,'10 ms'],[30,'30 ms'],[50,'50 ms']]),'Aplicar jitter'],loss:()=>['Configure a perda no caminho selecionado.',link()+range('loss','Perda de pacotes (%)',0,10,.5,0,[[1,'1%'],[2,'2%'],[5,'5%']]),'Aplicar perda'],clients:()=>['Adicione ou remova consumidores da mídia atual.',count()+edge()+select('policy','Política automática',[['adaptive','Adaptativa'],['latency','Menor latência'],['load','Menor carga'],['round-robin','Round Robin'],['random','Aleatória']]),'Aplicar quantidade'],routing:()=>['Escolha a política para novas sessões.',policy()+select('target','Edge a degradar',[['edge1','Edge 01'],['edge2','Edge 02']])+latency(),'Aplicar configuração'],cache:()=>['Solicite e repita o mesmo objeto em cache de teste.',select('edge','Edge',[['edge1','Edge 01'],['edge2','Edge 02']])+`<div class="q-stat"><div><small>Último cache</small><strong data-stat="cache">—</strong></div><div><small>Tempo total</small><strong data-stat="totalMs">—</strong></div></div>`,'Solicitar / repetir'],health:()=>['Observe a disponibilidade real dos dois Edges.',`<div class="q-stat"><div><small>Edge 01</small><strong data-stat="edge1">—</strong></div><div><small>Edge 02</small><strong data-stat="edge2">—</strong></div></div>`,'Atualizar estado'],reset:()=>['Remova as condições artificiais e encerre clientes virtuais. O vídeo não deve ser encerrado por esta ação.', '', 'Restaurar tudo']};
const groups = {
  "Condições de rede": ["abr", "band", "lat", "jit", "loss"],
  "Distribuição e entrega": ["clients", "routing", "cache", "health"],
  "Sessão de teste": ["reset"],
};

function mount(root, opts = {}) {
  let selected = "";
  let state = {};
  let desired = 0;
  const drafts = {};
  root.classList.add("mc-quick");
  const allowed = opts.publicDemo ? ["band", "lat", "jit", "clients", "reset"] : Object.keys(names);
  const visibleGroups = opts.publicDemo
    ? {"Condições de rede": ["band", "lat", "jit"], "Distribuição e entrega": ["clients"], "Sessão de teste": ["reset"]} : groups;
  const options = Object.entries(visibleGroups).map(([group, tools]) => `
    <optgroup label="${group}">${tools.map(key => `<option value="${key}">${names[key]}</option>`).join("")}</optgroup>
  `).join("");
  root.innerHTML = `
    <div class="q-picker"><label>Categoria<select data-quick-tool>${options}</select></label></div>
    <section class="q-body" aria-label="Configuração em edição"></section>
    <div class="q-feedback">
      <div class="q-applied" hidden><strong>Condição de rede confirmada</strong><p></p></div>
      <div class="q-response"><strong>Resposta do executor</strong><p class="q-state" role="status"></p></div>
    </div>
  `;
  const picker = root.querySelector("[data-quick-tool]");
  const panel = root.querySelector(".q-body");
  const feedback = root.querySelector(".q-state");
  const applied = root.querySelector(".q-applied");

  function emit(action, parameters = {}) {
    const detail = {tool:selected, action, parameters};
    root.dispatchEvent(new CustomEvent("minicdn:quick-command", {bubbles:true, detail}));
    if (!opts.connected) setFeedback("Referência de interface: comando não enviado ao backend.");
  }

  function syncFeedback() {
    // O perfil confirmado já está visível na linha de condição aplicada.
    feedback.parentElement.hidden = Boolean(state.applied &&
      feedback.textContent === "Confirmado no kernel · " + state.applied);
  }

  function setFeedback(message) {
    if (feedback.textContent !== message) feedback.textContent = message;
    syncFeedback();
  }

  function update(next) {
    state = {...state, ...next};
    if (Number.isInteger(next.count)) {
      desired = next.count;
      const view = panel.querySelector("[data-count-view]");
      if (view) view.textContent = desired;
    }
    for (const stat of panel.querySelectorAll("[data-stat]")) {
      stat.textContent = state[stat.dataset.stat] ?? "—";
    }
    applied.hidden = !state.applied;
    applied.querySelector("p").textContent = state.applied ?? "";
    if (typeof next.feedback === "string") setFeedback(next.feedback);
    else syncFeedback();
  }

  function remember() {
    if (!selected) return;
    drafts[selected] = Object.fromEntries([...panel.querySelectorAll("[data-value]")].map(input =>
      [input.dataset.value, input.type === "range" ? Number(input.value) : input.value]));
  }

  function open(key) {
    if (key && !allowed.includes(key)) return;
    remember();
    selected = key;
    picker.value = key;
    panel.hidden = !key;
    if (!key) {
      opts.onOpen?.("");
      return;
    }
    const [description, body, apply] = bodies[key]();
    const canRestore = ["abr", "band", "lat", "jit", "loss", "clients", "routing"].includes(key);
    panel.innerHTML = `
      <p class="q-help">${description}</p>
      <div class="q-fields">${body}</div>
      <div class="q-actions">
        <button class="q-primary" type="button" data-apply>${apply}</button>
        ${canRestore ? '<button type="button" data-reset>Restaurar</button>' : ""}
      </div>
    `;
    if (opts.publicDemo) {
      const link = panel.querySelector('[data-value="link"]');
      if (link) {
        for (const option of [...link.options]) {
          const originQuick = opts.originLatency && ["lat", "band"].includes(key) && option.value === "client-origin";
          if (!["player", "client-edge1", "client-edge2"].includes(option.value) && !originQuick) option.remove();
        }
      }
    }
    setFeedback(opts.connected ? "Aguardando estado do executor." : "Referência visual · sem conexão com a CDN.");
    const saved = drafts[key] ?? {};
    for (const input of panel.querySelectorAll("[data-value]")) {
      if (input.dataset.value in saved) input.value = saved[input.dataset.value];
      if (input.type !== "range") continue;
      const number = panel.querySelector(`[data-number="${input.dataset.value}"]`);
      number.value = input.value;
      input.oninput = () => { number.value = input.value; };
      number.onchange = () => {
        input.value = number.value;
        number.value = input.value;
      };
    }
    for (const preset of panel.querySelectorAll("[data-preset]")) {
      preset.onclick = () => {
        const input = panel.querySelector(`[data-value="${preset.dataset.preset}"]`);
        input.value = preset.dataset.presetValue;
        input.dispatchEvent(new Event("input"));
      };
    }
    panel.querySelector("[data-apply]").onclick = () => {
      remember();
      emit(key === "reset" ? "restore-all" : "apply", {...drafts[key], ...(key === "clients" ? {count:desired} : {})});
    };
    panel.querySelector("[data-reset]")?.addEventListener("click", () => emit("restore"));
    for (const button of panel.querySelectorAll("[data-count]")) {
      button.onclick = () => {
        desired = Math.max(0, Math.min(8, desired + Number(button.dataset.count)));
        panel.querySelector("[data-count-view]").textContent = desired;
        emit("set-count", {
          count:desired,
          edge:panel.querySelector('[data-value="edge"]').value,
          policy:panel.querySelector('[data-value="policy"]').value,
        });
      };
    }
    update({count:desired});
    opts.onOpen?.(key);
  }
  picker.addEventListener("change", () => open(picker.value));
  open(opts.publicDemo ? "band" : "abr");
  return {open, update, setFeedback};
}
global.MiniCDNQuickControls = {mount};
})(window);
