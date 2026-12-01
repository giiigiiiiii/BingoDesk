(() => {
    "use strict";
    const source = document.getElementById("report-data");
    if (!source) return;
    let data;
    try { data = JSON.parse(source.textContent); }
    catch (error) { console.error("Dados dos gráficos inválidos.", error); return; }
    const maps = {
        "partidas-evento": (data.partidas_evento || []).map(x => ({label:x.nome,value:x.partidas})),
        "numeros-partida": (data.numeros_partida || []).map(x => ({label:x.nome,value:x.valor})),
        temporal: (data.temporal || []).map(x => ({label:x.rotulo,value:x.valor})),
        duracoes: (data.duracoes || []).map(x => ({label:x.rotulo,value:x.valor}))
    };
    document.querySelectorAll("[data-chart]").forEach(container => {
        const items = maps[container.dataset.chart] || [];
        const max = Math.max(0, ...items.map(item => Number(item.value) || 0));
        if (!items.length || max === 0) {
            const empty = document.createElement("p");
            empty.className = "empty-chart";
            empty.textContent = "Sem dados para exibir.";
            container.appendChild(empty);
            return;
        }
        items.forEach(item => {
            const wrap = document.createElement("div");
            wrap.className = "bar-wrap";
            const value = document.createElement("span");
            value.className = "bar-value";
            value.textContent = String(item.value);
            const bar = document.createElement("span");
            bar.className = "bar";
            bar.style.height = `${Math.max(2, (Number(item.value) / max) * 145)}px`;
            bar.title = `${item.label}: ${item.value}`;
            const label = document.createElement("span");
            label.className = "bar-label";
            label.textContent = item.label;
            label.title = item.label;
            wrap.append(value, bar, label);
            container.appendChild(wrap);
        });
    });
})();
