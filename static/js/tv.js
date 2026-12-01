// =====================================
// BINGO SMART TV
// =====================================

// ----------------------------
// Relógio
// ----------------------------

function atualizarRelogio() {

    const agora = new Date();

    const hora = String(agora.getHours()).padStart(2, "0");

    const minuto = String(agora.getMinutes()).padStart(2, "0");

    const segundo = String(agora.getSeconds()).padStart(2, "0");

    document.getElementById("relogio").textContent =
        `${hora}:${minuto}:${segundo}`;

}

setInterval(atualizarRelogio, 1000);

atualizarRelogio();

// ----------------------------
// Buscar dados do servidor
// ----------------------------

let estadoAnterior = null;
let contextoAudio = null;
let somAtivado = false;

const botaoAtivarSom = document.getElementById("ativar-som");
const statusSom = document.getElementById("status-som");
const botaoTelaCheia = document.getElementById("tela-cheia");
const statusPausa = document.getElementById("status-pausa");

function recebeuNovoNumero(dados) {
    return (
        estadoAnterior !== null &&
        dados.numeros.length > estadoAnterior.numeros.length &&
        dados.ultimo_numero !== "--" &&
        dados.ultimo_numero !== estadoAnterior.ultimo_numero
    );
}

function animarUltimoNumero() {
    const bola = document.querySelector(".bola");

    bola.classList.remove("novo-numero");
    void bola.offsetWidth;
    bola.classList.add("novo-numero");

    setTimeout(() => {
        bola.classList.remove("novo-numero");
    }, 650);
}

function criarContextoAudio() {
    if (contextoAudio) {
        return contextoAudio;
    }

    const AudioContexto = window.AudioContext || window.webkitAudioContext;

    if (!AudioContexto) {
        throw new Error("Este navegador não oferece suporte à Web Audio API.");
    }

    contextoAudio = new AudioContexto();
    return contextoAudio;
}

function tocarSinal(frequenciaInicial, frequenciaFinal, duracao, ganhoMaximo) {
    if (!contextoAudio || contextoAudio.state !== "running") {
        return false;
    }

    const inicio = contextoAudio.currentTime;
    const oscilador = contextoAudio.createOscillator();
    const volume = contextoAudio.createGain();

    oscilador.type = "sine";
    oscilador.frequency.setValueAtTime(frequenciaInicial, inicio);
    oscilador.frequency.exponentialRampToValueAtTime(
        frequenciaFinal,
        inicio + Math.max(duracao - .05, .05)
    );

    volume.gain.setValueAtTime(.0001, inicio);
    volume.gain.exponentialRampToValueAtTime(ganhoMaximo, inicio + .02);
    volume.gain.exponentialRampToValueAtTime(.0001, inicio + duracao);

    oscilador.connect(volume);
    volume.connect(contextoAudio.destination);
    oscilador.start(inicio);
    oscilador.stop(inicio + duracao + .02);

    return true;
}

function tocarSomNovoNumero() {
    if (!somAtivado) {
        return;
    }

    try {
        if (!tocarSinal(660, 880, .28, .08)) {
            console.warn("O som está ativado, mas o AudioContext não está disponível.");
        }
    }
    catch (erro) {
        console.warn("Não foi possível reproduzir o efeito sonoro.", erro);
    }
}

async function ativarSom() {
    if (somAtivado) {
        somAtivado = false;
        botaoAtivarSom.textContent = "Ativar Som";
        statusSom.textContent = "Som silenciado.";
        return;
    }

    botaoAtivarSom.disabled = true;
    botaoAtivarSom.textContent = "Ativando...";
    statusSom.textContent = "";

    try {
        const audioContext = criarContextoAudio();
        await audioContext.resume();

        if (audioContext.state !== "running") {
            throw new Error(`AudioContext permaneceu no estado: ${audioContext.state}`);
        }

        if (!tocarSinal(520, 780, .18, .06)) {
            throw new Error("O sinal de teste não pôde ser reproduzido.");
        }

        somAtivado = true;
        botaoAtivarSom.textContent = "Silenciar Som";
        botaoAtivarSom.disabled = false;
        statusSom.textContent = "Som ativado.";
    }
    catch (erro) {
        somAtivado = false;
        botaoAtivarSom.textContent = "Ativar Som";
        botaoAtivarSom.disabled = false;
        statusSom.textContent =
            "Não foi possível ativar o som. Tente novamente.";
        console.error("Falha ao ativar o som da TV.", erro);
    }
}

botaoAtivarSom.addEventListener("click", ativarSom);

botaoTelaCheia.addEventListener("click", async function() {
    try {
        if (document.fullscreenElement) {
            await document.exitFullscreen();
        } else {
            await document.documentElement.requestFullscreen();
        }
    } catch (erro) {
        console.error("Não foi possível alternar a tela cheia.", erro);
    }
});

document.addEventListener("fullscreenchange", function() {
    botaoTelaCheia.textContent = document.fullscreenElement ? "Sair da Tela Cheia" : "Tela Cheia";
});

async function atualizarPainel() {

    try {

        const resposta = await fetch("/dados");

        if (!resposta.ok) {
            throw new Error(`Falha HTTP ${resposta.status} ao consultar /dados.`);
        }

        const dados = await resposta.json();

        if (
            !dados ||
            !Array.isArray(dados.numeros) ||
            !dados.numeros.every(numero =>
                Number.isInteger(numero) && numero >= 1 && numero <= 75
            ) ||
            !["--", "B", "I", "N", "G", "O"].includes(dados.ultima_letra) ||
            !(
                dados.ultimo_numero === "--" ||
                (
                    Number.isInteger(dados.ultimo_numero) &&
                    dados.ultimo_numero >= 1 &&
                    dados.ultimo_numero <= 75
                )
            )
        ) {
            throw new Error("O servidor retornou dados inválidos.");
        }

        const novoNumero = recebeuNovoNumero(dados);
        statusPausa.hidden = dados.pausado !== true;

        // Último número

        document.getElementById("numero").textContent =
            dados.ultimo_numero;

        document.getElementById("letra").textContent =
            dados.ultima_letra;

        // Histórico

        const historico = document.getElementById("historico-tv");

        historico.innerHTML = "";

        dados.numeros.slice().reverse().forEach(numero => {

            const item = document.createElement("div");

            item.className = "item";

            item.textContent = numero;

            historico.appendChild(item);

        });

        if (novoNumero) {
            animarUltimoNumero();
            tocarSomNovoNumero();
        }

        estadoAnterior = {
            ultimo_numero: dados.ultimo_numero,
            numeros: dados.numeros.slice()
        };

    }

    catch (erro) {

        console.error(
            "Não foi possível atualizar o painel da TV. " +
            "A última informação válida será mantida.",
            erro
        );

    }

}

setInterval(atualizarPainel, 1000);

atualizarPainel();
