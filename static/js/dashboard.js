const statusSincronizacao = document.getElementById("status-sincronizacao");

function definirTexto(id, valor) {
    const elemento = document.getElementById(id);

    if (elemento) {
        elemento.textContent = valor;
    }
}

function atualizarPartidaAtiva(partida) {
    const conteudoPartida = document.getElementById("partida-ativa");
    const semPartida = document.getElementById("sem-partida");

    if (!partida) {
        conteudoPartida?.classList.add("d-none");
        semPartida?.classList.remove("d-none");
        return;
    }

    conteudoPartida?.classList.remove("d-none");
    semPartida?.classList.add("d-none");
    definirTexto("partida-nome", partida.nome);
    definirTexto("partida-status", partida.status.toUpperCase());
    definirTexto("partida-inicio", partida.criada_em_formatada);
    definirTexto("partida-tempo", partida.tempo_formatado);
    definirTexto("ultimo-numero", partida.ultimo_numero ?? "--");
    definirTexto("ultima-letra", partida.ultima_letra);
    definirTexto("quantidade-chamada", partida.quantidade_numeros);
    definirTexto("quantidade-restante", partida.quantidade_restante);
    definirTexto(
        "progresso-texto",
        `${partida.quantidade_numeros} / 75 · ${partida.percentual}%`
    );

    const barra = document.getElementById("barra-progresso");
    const progresso = barra?.closest(".progress");

    if (barra) {
        barra.style.width = `${partida.percentual}%`;
    }

    if (progresso) {
        progresso.setAttribute("aria-valuenow", partida.quantidade_numeros);
    }
}

function atualizarLetras(letras) {
    Object.entries(letras).forEach(([letra, dados]) => {
        definirTexto(`letra-${letra}-quantidade`, `${dados.quantidade} / 15`);
        definirTexto(`letra-${letra}-percentual`, `${dados.percentual}%`);
    });
}

function atualizarGerais(dados) {
    const gerais = dados.gerais;
    definirTexto("total-partidas", gerais.total_partidas);
    definirTexto("partidas-encerradas", gerais.partidas_encerradas);
    definirTexto("partidas-ativas", gerais.partidas_ativas);
    definirTexto("total-numeros", gerais.total_numeros);
    definirTexto("media-numeros", gerais.media_numeros);
    definirTexto("maior-quantidade", gerais.maior_quantidade);
    definirTexto("dashboard-evento-nome", dados.evento_ativo.nome);
    definirTexto(
        "sistema-total-partidas",
        dados.gerais_sistema.total_partidas
    );
    definirTexto(
        "sistema-total-numeros",
        dados.gerais_sistema.total_numeros
    );
    definirTexto(
        "sistema-media-numeros",
        dados.gerais_sistema.media_numeros
    );

    const encerrada = dados.ultima_partida_encerrada;
    definirTexto(
        "ultima-encerrada",
        encerrada
            ? `${encerrada.nome} · ${encerrada.encerrada_em_formatada}`
            : "Nenhuma partida encerrada"
    );
}

function atualizarUltimasPartidas(partidas) {
    const corpo = document.getElementById("ultimas-partidas");

    if (!corpo) {
        return;
    }

    corpo.replaceChildren();

    if (partidas.length === 0) {
        const linha = document.createElement("tr");
        const celula = document.createElement("td");
        celula.colSpan = 6;
        celula.textContent = "Nenhuma partida encontrada.";
        linha.appendChild(celula);
        corpo.appendChild(linha);
        return;
    }

    partidas.forEach((partida) => {
        const linha = document.createElement("tr");
        const valores = [
            partida.nome,
            partida.status.toUpperCase(),
            partida.criada_em_formatada,
            partida.tempo_formatado,
            partida.quantidade_numeros
        ];

        valores.forEach((valor) => {
            const celula = document.createElement("td");
            celula.textContent = valor;
            linha.appendChild(celula);
        });

        const celulaAcao = document.createElement("td");
        const link = document.createElement("a");
        link.className = "details-link";
        link.href = `/historico/${partida.id}`;
        link.textContent = "Detalhes";
        celulaAcao.appendChild(link);
        linha.appendChild(celulaAcao);
        corpo.appendChild(linha);
    });
}

async function atualizarDashboard() {
    try {
        const resposta = await fetch("/dashboard/dados", {
            cache: "no-store"
        });

        if (!resposta.ok) {
            throw new Error(`HTTP ${resposta.status}`);
        }

        const resultado = await resposta.json();

        if (resultado.status !== "ok" || !resultado.dados) {
            throw new Error("Resposta inválida do dashboard.");
        }

        atualizarPartidaAtiva(resultado.dados.partida_ativa);
        atualizarLetras(resultado.dados.letras);
        atualizarGerais(resultado.dados);
        atualizarUltimasPartidas(resultado.dados.ultimas_partidas);
        statusSincronizacao.textContent = "Atualizado agora";
        statusSincronizacao.classList.remove("is-error");
    } catch (erro) {
        statusSincronizacao.textContent = "Falha ao atualizar; tentando novamente";
        statusSincronizacao.classList.add("is-error");
        console.error("Falha ao sincronizar o dashboard:", erro);
    }
}

setInterval(atualizarDashboard, 1000);
