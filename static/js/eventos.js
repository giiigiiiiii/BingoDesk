const formularioEvento = document.getElementById("form-novo-evento");
const botaoCriarEvento = document.getElementById("criar-evento");
const statusEvento = document.getElementById("status-evento");

formularioEvento?.addEventListener("submit", async function(evento) {
    evento.preventDefault();

    if (!formularioEvento.reportValidity()) {
        return;
    }

    const nome = document.getElementById("evento-nome").value.trim();
    const descricao = document.getElementById("evento-descricao").value.trim();

    if (!confirm(`Deseja encerrar o evento atual e iniciar "${nome}"?`)) {
        return;
    }

    botaoCriarEvento.disabled = true;
    statusEvento.textContent = "Criando evento...";
    statusEvento.className = "";

    try {
        const resposta = await fetch("/eventos/criar", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ nome, descricao })
        });
        const resultado = await resposta.json().catch(() => null);

        if (!resposta.ok) {
            throw new Error(
                resultado?.mensagem || "Não foi possível criar o evento."
            );
        }

        statusEvento.textContent = resultado.mensagem;
        statusEvento.className = "success";
        window.location.reload();
    } catch (erro) {
        statusEvento.textContent =
            erro.message || "Servidor indisponível. Tente novamente.";
        statusEvento.className = "error";
        botaoCriarEvento.disabled = false;
    }
});
