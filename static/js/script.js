// =====================================================
// BINGO SMART - OPERADOR
// =====================================================

let numerosChamados = [];

const campo = document.getElementById("numero");
const botao = document.getElementById("adicionar");
const ultimo = document.getElementById("numero-atual");
const lista = document.getElementById("lista");
const total = document.getElementById("total");
const restantes = document.getElementById("restantes");
const reiniciar = document.getElementById("reiniciar");
const desfazer = document.getElementById("desfazer");
const seletorTempo = document.getElementById("tempo-espera");
const tempoRestante = document.getElementById("tempo-restante");
const pularEspera = document.getElementById("pular-espera");
const dialogoNovaPartida = document.getElementById("nova-partida-dialog");
const formularioNovaPartida = document.getElementById("nova-partida-form");
const nomePartida = document.getElementById("nome-partida");
const cancelarNovaPartida = document.getElementById("cancelar-nova-partida");
const botaoConfirmarNovaPartida = document.getElementById("confirmar-nova-partida");
const eventoAtivoNome = document.getElementById("evento-ativo-nome");
const pausar = document.getElementById("pausar");
const copiarLinkTv = document.getElementById("copiar-link-tv");

let assinaturaEstado = null;
let sincronizacaoEmAndamento = false;
let operacaoEmAndamento = false;
let esperaAtiva = false;
let intervaloEspera = null;
let segundosRestantes = 0;
let pollingOperadorMs = 1000;
let temporizadorSincronizacao = null;
let confirmarDesfazer = true;
let confirmacaoNovaPartidaHabilitada = true;
let nomePadraoPartida = "Nova Partida";
let assinaturaConfiguracoes = null;

function obterConfiguracoesIniciais() {
    const elemento = document.getElementById("configuracoes-operador");

    if (!elemento) {
        return {};
    }

    try {
        return JSON.parse(elemento.textContent);
    } catch (erro) {
        console.error("Não foi possível ler as configurações iniciais.", erro);
        return {};
    }
}

function aplicarConfiguracoes(configuracoes, forcarTempo = false) {
    if (!configuracoes || typeof configuracoes !== "object") {
        return;
    }

    const novaAssinatura = JSON.stringify(configuracoes);
    const configuracoesMudaram = novaAssinatura !== assinaturaConfiguracoes;

    if (
        Number.isInteger(configuracoes.polling_operador_ms) &&
        configuracoes.polling_operador_ms >= 500 &&
        configuracoes.polling_operador_ms <= 5000
    ) {
        pollingOperadorMs = configuracoes.polling_operador_ms;
    }

    confirmarDesfazer = configuracoes.confirmar_desfazer !== false;
    confirmacaoNovaPartidaHabilitada =
        configuracoes.confirmar_nova_partida !== false;

    if (
        typeof configuracoes.nome_padrao_partida === "string" &&
        configuracoes.nome_padrao_partida.trim()
    ) {
        nomePadraoPartida = configuracoes.nome_padrao_partida.trim();
    }

    if (
        (forcarTempo || configuracoesMudaram) &&
        !esperaAtiva &&
        Number.isInteger(configuracoes.tempo_espera_padrao) &&
        configuracoes.tempo_espera_padrao >= 0 &&
        configuracoes.tempo_espera_padrao <= 300
    ) {
        seletorTempo.value = configuracoes.tempo_espera_padrao;
    }

    assinaturaConfiguracoes = novaAssinatura;
}

botao.addEventListener("click", adicionarNumero);

campo.addEventListener("keydown", function(e) {
    if (e.key === "Enter") {
        adicionarNumero();
    }
});

function atualizarTempoRestante() {
    tempoRestante.textContent = `${segundosRestantes} s`;
}

function encerrarEspera() {
    if (intervaloEspera) {
        clearInterval(intervaloEspera);
        intervaloEspera = null;
    }

    esperaAtiva = false;
    segundosRestantes = 0;
    atualizarTempoRestante();
    botao.disabled = false;
    seletorTempo.disabled = false;
    pularEspera.disabled = true;
}

function iniciarEspera() {
    const duracao = Number(seletorTempo.value);

    encerrarEspera();

    if (!Number.isInteger(duracao) || duracao <= 0) {
        return;
    }

    esperaAtiva = true;
    segundosRestantes = Math.min(duracao, 300);
    atualizarTempoRestante();
    botao.disabled = true;
    seletorTempo.disabled = true;
    pularEspera.disabled = false;

    intervaloEspera = setInterval(() => {
        segundosRestantes -= 1;
        atualizarTempoRestante();

        if (segundosRestantes <= 0) {
            encerrarEspera();
        }
    }, 1000);
}

pularEspera.addEventListener("click", function() {
    encerrarEspera();
    campo.focus();
});

function descobrirLetra(numero) {
    if (numero >= 1 && numero <= 15) return "B";
    if (numero >= 16 && numero <= 30) return "I";
    if (numero >= 31 && numero <= 45) return "N";
    if (numero >= 46 && numero <= 60) return "G";
    return "O";
}

function atualizarEstatisticas() {
    if (total) {
        total.textContent = numerosChamados.length;
    }

    if (restantes) {
        restantes.textContent = 75 - numerosChamados.length;
    }
}

function limparInterface() {
    numerosChamados = [];

    document.querySelectorAll(".grade-bingo .numero").forEach(item => {
        item.classList.remove("marcado");
    });

    ultimo.innerHTML = `
        <div class="letra">--</div>
        <div class="valor">--</div>
    `;

    lista.innerHTML = "";
    atualizarEstatisticas();
}

function criarItemHistorico(numero, hora = null) {
    const item = document.createElement("div");
    item.className = "numero marcado";

    const destaque = document.createElement("strong");
    destaque.textContent = `${descobrirLetra(numero)} ${numero}`;
    item.appendChild(destaque);

    if (hora) {
        item.appendChild(document.createElement("br"));

        const horario = document.createElement("small");
        horario.textContent = hora;
        item.appendChild(horario);
    }

    return item;
}

function validarDados(dados) {
    return (
        dados &&
        Array.isArray(dados.numeros) &&
        dados.numeros.every(numero =>
            Number.isInteger(numero) && numero >= 1 && numero <= 75
        ) &&
        ["--", "B", "I", "N", "G", "O"].includes(dados.ultima_letra) &&
        (
            dados.ultimo_numero === "--" ||
            (
                Number.isInteger(dados.ultimo_numero) &&
                dados.ultimo_numero >= 1 &&
                dados.ultimo_numero <= 75
            )
        )
    );
}

function reconstruirInterface(dados, horaUltimo = null) {
    if (!validarDados(dados)) {
        throw new Error("O servidor retornou dados inválidos.");
    }

    limparInterface();
    numerosChamados = dados.numeros.slice();
    atualizarControlePausa(dados.pausado === true);

    if (eventoAtivoNome && dados.evento?.nome) {
        eventoAtivoNome.textContent = dados.evento.nome;
    }

    numerosChamados.forEach(numero => {
        const bola = document.getElementById("n" + numero);

        if (bola) {
            bola.classList.add("marcado");
        }
    });

    numerosChamados.slice().reverse().forEach((numero, indice) => {
        lista.appendChild(
            criarItemHistorico(numero, indice === 0 ? horaUltimo : null)
        );
    });

    if (numerosChamados.length > 0) {
        ultimo.innerHTML = `
            <div class="letra">${dados.ultima_letra}</div>
            <div class="valor">${dados.ultimo_numero}</div>
        `;
    }

    atualizarEstatisticas();
    assinaturaEstado = JSON.stringify(dados);
}

function atualizarControlePausa(estaPausada) {
    if (!pausar) {
        return;
    }

    pausar.textContent = estaPausada ? "Retomar Partida" : "Pausar Partida";
    pausar.setAttribute("aria-pressed", String(estaPausada));
    pausar.classList.toggle("pausada", estaPausada);
    botao.disabled = estaPausada || esperaAtiva || operacaoEmAndamento;
    campo.disabled = estaPausada;
}

async function carregarEstado() {
    try {
        const resposta = await fetch("/dados");

        if (!resposta.ok) {
            throw new Error("Não foi possível carregar os dados da partida.");
        }

        const dados = await resposta.json();
        aplicarConfiguracoes(dados.configuracoes, true);
        reconstruirInterface(dados);
    }
    catch (erro) {
        alert(erro.message || "Servidor indisponível. Tente novamente.");
    }
}

async function sincronizarEstado() {
    if (sincronizacaoEmAndamento || operacaoEmAndamento) {
        return;
    }

    sincronizacaoEmAndamento = true;

    try {
        const resposta = await fetch("/dados");

        if (!resposta.ok) {
            throw new Error(
                `Falha HTTP ${resposta.status} ao sincronizar a partida.`
            );
        }

        const dados = await resposta.json();
        aplicarConfiguracoes(dados.configuracoes);

        if (operacaoEmAndamento) {
            return;
        }

        if (!validarDados(dados)) {
            throw new Error("O servidor retornou dados inválidos.");
        }

        const novaAssinatura = JSON.stringify(dados);

        if (novaAssinatura !== assinaturaEstado) {
            const recebeuNovoNumero =
                dados.numeros.length > numerosChamados.length;

            const recebeuRemocao =
                dados.numeros.length < numerosChamados.length;

            reconstruirInterface(dados);

            if (recebeuNovoNumero) {
                iniciarEspera();
            }
            else if (recebeuRemocao) {
                encerrarEspera();
            }
        }
    }
    catch (erro) {
        console.error(
            "Não foi possível sincronizar o painel do operador.",
            erro
        );
    }
    finally {
        sincronizacaoEmAndamento = false;
    }
}

async function adicionarNumero() {
    if (esperaAtiva) {
        alert(`Aguarde ${segundosRestantes} s ou use "Pular Espera".`);
        return;
    }

    const numero = Number(campo.value);

    if (!Number.isInteger(numero)) {
        alert("Digite um número inteiro.");
        campo.focus();
        return;
    }

    if (numero < 1 || numero > 75) {
        alert("Digite um número entre 1 e 75.");
        campo.focus();
        return;
    }

    operacaoEmAndamento = true;
    botao.disabled = true;

    try {
        const resposta = await fetch("/atualizar", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                numero: numero
            })
        });

        const resultado = await resposta.json().catch(() => null);

        if (!resposta.ok) {
            throw new Error(
                resultado?.mensagem ||
                "Não foi possível registrar o número."
            );
        }

        if (!resultado || resultado.status !== "ok" || !resultado.dados) {
            throw new Error("O servidor retornou uma resposta inválida.");
        }

        const hora = new Date().toLocaleTimeString("pt-BR", {
            hour: "2-digit",
            minute: "2-digit"
        });

        reconstruirInterface(resultado.dados, hora);
        campo.value = "";
        iniciarEspera();
    }
    catch (erro) {
        alert(erro.message || "Servidor indisponível. Tente novamente.");
    }
    finally {
        operacaoEmAndamento = false;
        botao.disabled = esperaAtiva;
        campo.focus();
    }
}

if (pausar) {
    pausar.addEventListener("click", async function() {
        const retomar = pausar.getAttribute("aria-pressed") === "true";
        pausar.disabled = true;

        try {
            const resposta = await fetch(retomar ? "/retomar" : "/pausar", {
                method: "POST"
            });
            const resultado = await resposta.json().catch(() => null);

            if (!resposta.ok || !resultado?.dados) {
                throw new Error(resultado?.mensagem || "Não foi possível alterar a pausa.");
            }

            reconstruirInterface(resultado.dados);
        }
        catch (erro) {
            alert(erro.message || "Servidor indisponível. Tente novamente.");
        }
        finally {
            pausar.disabled = false;
        }
    });
}

if (copiarLinkTv) {
    copiarLinkTv.addEventListener("click", async function() {
        const link = new URL("/tv", window.location.origin).href;

        try {
            await navigator.clipboard.writeText(link);
            copiarLinkTv.textContent = "Link Copiado!";
            setTimeout(() => { copiarLinkTv.textContent = "Copiar Link da TV"; }, 1800);
        }
        catch (erro) {
            window.prompt("Copie o link da TV:", link);
        }
    });
}

if (reiniciar) {
    reiniciar.addEventListener("click", function() {
        nomePartida.value = nomePadraoPartida;
        dialogoNovaPartida.showModal();
        nomePartida.select();
        nomePartida.focus();
    });
}

cancelarNovaPartida.addEventListener("click", function() {
    dialogoNovaPartida.close();
    campo.focus();
});

formularioNovaPartida.addEventListener("submit", async function(evento) {
    evento.preventDefault();

    const nome = nomePartida.value.trim();

    if (!nome) {
        alert("Informe um nome para a nova partida.");
        nomePartida.focus();
        return;
    }

    if (nome.length > 100) {
        alert("O nome da partida deve ter no máximo 100 caracteres.");
        nomePartida.focus();
        return;
    }

    if (
        confirmacaoNovaPartidaHabilitada &&
        !confirm(`Deseja iniciar a nova partida "${nome}"?`)
    ) {
        return;
    }

        operacaoEmAndamento = true;
        reiniciar.disabled = true;
        botaoConfirmarNovaPartida.disabled = true;
        cancelarNovaPartida.disabled = true;
        nomePartida.disabled = true;

        try {
            const resposta = await fetch("/reiniciar", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    nome: nome
                })
            });

            const resultado = await resposta.json().catch(() => null);

            if (!resposta.ok) {
                throw new Error(
                    resultado?.mensagem ||
                    "Não foi possível reiniciar a partida."
                );
            }

            if (!resultado || resultado.status !== "ok" || !resultado.dados) {
                throw new Error("O servidor retornou uma resposta inválida.");
            }

            reconstruirInterface(resultado.dados);
            encerrarEspera();
            dialogoNovaPartida.close();
        }
        catch (erro) {
            alert(erro.message || "Servidor indisponível. Tente novamente.");
        }
        finally {
            operacaoEmAndamento = false;
            reiniciar.disabled = false;
            botaoConfirmarNovaPartida.disabled = false;
            cancelarNovaPartida.disabled = false;
            nomePartida.disabled = false;
            campo.focus();
        }
});

if (desfazer) {
    desfazer.addEventListener("click", async function() {
        if (
            confirmarDesfazer &&
            !confirm("Deseja desfazer o último número chamado?")
        ) {
            return;
        }

        operacaoEmAndamento = true;
        desfazer.disabled = true;

        try {
            const resposta = await fetch("/desfazer", {
                method: "POST"
            });

            const resultado = await resposta.json().catch(() => null);

            if (!resposta.ok) {
                throw new Error(
                    resultado?.mensagem ||
                    "Não foi possível desfazer o último número."
                );
            }

            if (!resultado || resultado.status !== "ok" || !resultado.dados) {
                throw new Error("O servidor retornou uma resposta inválida.");
            }

            reconstruirInterface(resultado.dados);
            encerrarEspera();
            alert(resultado.mensagem);
        }
        catch (erro) {
            alert(erro.message || "Servidor indisponível. Tente novamente.");
        }
        finally {
            operacaoEmAndamento = false;
            desfazer.disabled = false;
            campo.focus();
        }
    });
}

atualizarEstatisticas();
aplicarConfiguracoes(obterConfiguracoesIniciais(), true);

function agendarSincronizacao() {
    clearTimeout(temporizadorSincronizacao);
    temporizadorSincronizacao = setTimeout(async () => {
        await sincronizarEstado();
        agendarSincronizacao();
    }, pollingOperadorMs);
}

carregarEstado().finally(agendarSincronizacao);
