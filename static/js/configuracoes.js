const formulario = document.getElementById("form-configuracoes");
const botaoSalvar = document.getElementById("salvar-configuracoes");
const statusConfiguracoes = document.getElementById("status-configuracoes");

function lerInteiro(id) {
    const valor = Number(document.getElementById(id).value);
    return Number.isInteger(valor) ? valor : null;
}

function mostrarStatus(mensagem, tipo) {
    statusConfiguracoes.textContent = mensagem;
    statusConfiguracoes.className = tipo;
}

formulario.addEventListener("submit", async function(evento) {
    evento.preventDefault();

    if (!formulario.reportValidity()) {
        return;
    }

    const dados = {
        tempo_espera_padrao: lerInteiro("tempo-espera-padrao"),
        polling_operador_ms: lerInteiro("polling-operador"),
        polling_tv_ms: lerInteiro("polling-tv"),
        som_habilitado: document.getElementById("som-habilitado").checked,
        animacao_habilitada: document.getElementById("animacao-habilitada").checked,
        confirmar_desfazer: document.getElementById("confirmar-desfazer").checked,
        confirmar_nova_partida: document.getElementById("confirmar-nova-partida").checked,
        nome_padrao_partida: document.getElementById("nome-padrao-partida").value.trim()
    };

    botaoSalvar.disabled = true;
    mostrarStatus("Salvando...", "");

    try {
        const resposta = await fetch("/configuracoes/salvar", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(dados)
        });
        const resultado = await resposta.json().catch(() => null);

        if (!resposta.ok) {
            throw new Error(
                resultado?.mensagem ||
                "Não foi possível salvar as configurações."
            );
        }

        document.getElementById("nome-padrao-partida").value =
            resultado.dados.nome_padrao_partida;
        mostrarStatus(resultado.mensagem, "success");
    } catch (erro) {
        mostrarStatus(
            erro.message || "Servidor indisponível. Tente novamente.",
            "error"
        );
    } finally {
        botaoSalvar.disabled = false;
    }
});
