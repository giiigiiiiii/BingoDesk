import csv
import io
import os
import re
import sqlite3
import tempfile
import threading
import unicodedata
from collections import Counter
from datetime import date, datetime
from urllib.parse import urlencode

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import BadRequest

from database import (
    adicionar_numero,
    desfazer_ultimo_numero,
    encerrar_e_criar_partida,
    encerrar_evento_e_criar_novo,
    inicializar_banco,
    consultar_relatorio,
    listar_eventos,
    listar_eventos_para_relatorio,
    listar_partidas,
    obter_configuracoes,
    obter_detalhes_partida,
    obter_detalhes_evento,
    obter_evento_ativo,
    obter_evento_por_id,
    obter_estatisticas_dashboard,
    obter_estado_partida_ativa,
    salvar_configuracoes
)


app = Flask(__name__)
_caminho_banco_padrao = (
    os.path.join(tempfile.gettempdir(), "bingo.db")
    if os.environ.get("VERCEL")
    else os.path.join(app.instance_path, "bingo.db")
)
app.config["DATABASE"] = os.environ.get(
    "BINGO_DATABASE_PATH",
    _caminho_banco_padrao
)
app.config["PARTIDA_PAUSADA"] = False
app.config["LOCK_PARTIDA"] = threading.RLock()


def descobrir_letra(numero):
    if numero <= 15:
        return "B"
    if numero <= 30:
        return "I"
    if numero <= 45:
        return "N"
    if numero <= 60:
        return "G"
    return "O"


def formatar_data_hora(valor):
    if not valor:
        return None

    try:
        data_hora = datetime.fromisoformat(valor)
    except (TypeError, ValueError):
        app.logger.warning(
            "Data ou hora inválida encontrada para exibição: %r",
            valor
        )
        return str(valor)

    return data_hora.strftime("%d/%m/%Y %H:%M:%S")


def preparar_detalhes(detalhes):
    numeros = detalhes["numeros"]

    for numero in numeros:
        numero["letra"] = descobrir_letra(numero["numero"])
        numero["chamado_em_formatado"] = formatar_data_hora(
            numero["chamado_em"]
        )

    detalhes["quantidade_numeros"] = len(numeros)
    detalhes["ultimo_numero"] = numeros[-1]["numero"] if numeros else None
    detalhes["ultima_letra"] = (
        descobrir_letra(numeros[-1]["numero"]) if numeros else None
    )
    detalhes["criada_em_formatada"] = formatar_data_hora(
        detalhes["partida"]["criada_em"]
    )
    detalhes["encerrada_em_formatada"] = formatar_data_hora(
        detalhes["partida"]["encerrada_em"]
    )
    return detalhes


def proteger_celula_csv(valor):
    texto = "" if valor is None else str(valor)

    if texto.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")) or (
        texto.startswith(("\t", "\r", "\n"))
    ):
        return f"'{texto}"

    return texto


def criar_nome_csv(partida, evento=None):
    nome_normalizado = unicodedata.normalize("NFKD", partida["nome"])
    nome_ascii = nome_normalizado.encode("ascii", "ignore").decode("ascii")
    trecho = re.sub(r"[^a-zA-Z0-9]+", "-", nome_ascii).strip("-").lower()
    trecho = trecho[:60].rstrip("-")
    base = (
        f"evento-{evento['id']}-partida-{partida['id']}"
        if evento
        else f"partida-{partida['id']}"
    )

    if trecho:
        base = f"{base}-{trecho}"

    return f"{base}.csv"


def calcular_duracao_segundos(inicio, fim=None):
    try:
        inicio_data = datetime.fromisoformat(inicio)
        fim_data = (
            datetime.fromisoformat(fim)
            if fim
            else datetime.now().astimezone()
        )

        if inicio_data.tzinfo is None:
            inicio_data = inicio_data.astimezone()

        if fim_data.tzinfo is None:
            fim_data = fim_data.astimezone()

        return max(0, int((fim_data - inicio_data).total_seconds()))
    except (TypeError, ValueError):
        app.logger.warning(
            "Não foi possível calcular a duração entre %r e %r.",
            inicio,
            fim
        )
        return 0


def formatar_duracao(segundos):
    horas, restante = divmod(max(0, int(segundos)), 3600)
    minutos, segundos = divmod(restante, 60)
    return f"{horas:02d}h {minutos:02d}min {segundos:02d}s"


def preparar_dashboard(resultado):
    evento = resultado.get("evento_ativo")
    if evento is not None:
        evento["criado_em_formatado"] = formatar_data_hora(
            evento["criado_em"]
        )

    partida = resultado["partida_ativa"]

    if partida is not None:
        quantidade = partida["quantidade_numeros"]
        partida["quantidade_restante"] = max(0, 75 - quantidade)
        partida["percentual"] = round((quantidade / 75) * 100, 2)
        partida["ultima_letra"] = (
            descobrir_letra(partida["ultimo_numero"])
            if partida["ultimo_numero"] is not None
            else "--"
        )
        partida["criada_em_formatada"] = formatar_data_hora(
            partida["criada_em"]
        )
        partida["tempo_segundos"] = calcular_duracao_segundos(
            partida["criada_em"],
            partida["encerrada_em"]
        )
        partida["tempo_formatado"] = formatar_duracao(
            partida["tempo_segundos"]
        )

    resultado["letras"] = {
        letra: {
            "quantidade": quantidade,
            "percentual": round((quantidade / 15) * 100, 2)
        }
        for letra, quantidade in resultado["letras"].items()
    }

    gerais = resultado["gerais"]
    gerais["media_numeros"] = round(gerais["media_numeros"], 2)
    gerais_sistema = resultado.get("gerais_sistema")
    if gerais_sistema is not None:
        gerais_sistema["media_numeros"] = round(
            gerais_sistema["media_numeros"],
            2
        )

    ultima_encerrada = resultado["ultima_partida_encerrada"]
    if ultima_encerrada is not None:
        ultima_encerrada["encerrada_em_formatada"] = formatar_data_hora(
            ultima_encerrada["encerrada_em"]
        )

    for item in resultado["ultimas_partidas"]:
        item["criada_em_formatada"] = formatar_data_hora(item["criada_em"])
        item["tempo_segundos"] = calcular_duracao_segundos(
            item["criada_em"],
            item["encerrada_em"]
        )
        item["tempo_formatado"] = formatar_duracao(item["tempo_segundos"])

    return resultado


def montar_estado(resultado):
    numeros = resultado["numeros"]
    partida = resultado["partida"]
    evento = resultado["evento"]

    estado = {
        "evento": {
            "id": evento["id"],
            "nome": evento["nome"],
            "status": evento["status"]
        },
        "partida": {
            "id": partida["id"],
            "nome": partida["nome"],
            "criada_em": partida["criada_em"],
            "status": partida["status"]
        },
        "ultimo_numero": "--",
        "ultima_letra": "--",
        "numeros": numeros,
        "pausado": app.config["PARTIDA_PAUSADA"]
    }

    if numeros:
        estado["ultimo_numero"] = numeros[-1]
        estado["ultima_letra"] = descobrir_letra(numeros[-1])

    return estado


def obter_estado():
    estado = montar_estado(
        obter_estado_partida_ativa(app.config["DATABASE"])
    )
    estado["configuracoes"] = obter_configuracoes(app.config["DATABASE"])
    return estado


def validar_configuracoes(dados):
    campos_inteiros = {
        "tempo_espera_padrao": (0, 300),
        "polling_operador_ms": (500, 5000),
        "polling_tv_ms": (500, 5000)
    }
    campos_booleanos = (
        "som_habilitado",
        "animacao_habilitada",
        "confirmar_desfazer",
        "confirmar_nova_partida"
    )
    campos_obrigatorios = {
        *campos_inteiros,
        *campos_booleanos,
        "nome_padrao_partida"
    }

    if not isinstance(dados, dict):
        return None, "O JSON deve ser um objeto."

    ausentes = campos_obrigatorios - dados.keys()
    if ausentes:
        return None, "Todos os campos de configuração são obrigatórios."

    configuracoes = {}

    for campo, (minimo, maximo) in campos_inteiros.items():
        valor = dados[campo]

        if isinstance(valor, bool) or not isinstance(valor, int):
            return None, f"O campo '{campo}' deve ser um número inteiro."

        if valor < minimo or valor > maximo:
            return (
                None,
                f"O campo '{campo}' deve estar entre {minimo} e {maximo}."
            )

        configuracoes[campo] = valor

    for campo in campos_booleanos:
        if not isinstance(dados[campo], bool):
            return None, f"O campo '{campo}' deve ser verdadeiro ou falso."

        configuracoes[campo] = dados[campo]

    nome = dados["nome_padrao_partida"]

    if not isinstance(nome, str):
        return None, "O nome padrão da partida deve ser um texto."

    nome = nome.strip()

    if not nome:
        return None, "O nome padrão da partida não pode ficar vazio."

    if len(nome) > 100:
        return None, "O nome padrão da partida deve ter no máximo 100 caracteres."

    configuracoes["nome_padrao_partida"] = nome
    return configuracoes, None


def validar_evento(dados):
    if not isinstance(dados, dict):
        return None, "O JSON deve ser um objeto."

    if "nome" not in dados:
        return None, "O campo 'nome' é obrigatório."

    nome = dados["nome"]
    if not isinstance(nome, str):
        return None, "O nome do evento deve ser um texto."

    nome = nome.strip()
    if not nome:
        return None, "Informe um nome para o evento."
    if len(nome) > 100:
        return None, "O nome do evento deve ter no máximo 100 caracteres."

    descricao = dados.get("descricao", "")
    if not isinstance(descricao, str):
        return None, "A descrição do evento deve ser um texto."

    descricao = descricao.strip()
    if len(descricao) > 500:
        return None, "A descrição deve ter no máximo 500 caracteres."

    return {
        "nome": nome,
        "descricao": descricao
    }, None


OPCOES_POR_PAGINA = (10, 25, 50, 100)
ORDENACOES_RELATORIO = {
    "mais_recente",
    "mais_antigo",
    "maior_quantidade",
    "menor_quantidade",
    "maior_duracao",
    "menor_duracao"
}


def validar_filtros_relatorio(argumentos, evento_forcado=None):
    evento_texto = (
        str(evento_forcado)
        if evento_forcado is not None
        else argumentos.get("evento_id", "todos").strip()
    )
    if evento_texto in ("todos", "ativo"):
        evento_id = evento_texto
    elif evento_texto.isdigit() and int(evento_texto) > 0:
        evento_id = int(evento_texto)
    else:
        return None, "Evento inválido."

    status_evento = argumentos.get("status_evento", "todos").strip()
    if status_evento not in ("todos", "ativo", "encerrado"):
        return None, "Status de evento inválido."

    status_partida = argumentos.get("status_partida", "todas").strip()
    if status_partida not in ("todas", "ativa", "encerrada"):
        return None, "Status de partida inválido."

    ordenacao = argumentos.get("ordenacao", "mais_recente").strip()
    if ordenacao not in ORDENACOES_RELATORIO:
        return None, "Ordenação inválida."

    datas = {}
    for campo in ("data_inicio", "data_fim"):
        valor = argumentos.get(campo, "").strip()
        if valor:
            try:
                date.fromisoformat(valor)
            except ValueError:
                return None, f"{campo.replace('_', ' ').title()} inválida."
        datas[campo] = valor
    if (
        datas["data_inicio"]
        and datas["data_fim"]
        and datas["data_inicio"] > datas["data_fim"]
    ):
        return None, "A data inicial não pode ser posterior à data final."

    try:
        pagina = int(argumentos.get("pagina", "1"))
        por_pagina = int(argumentos.get("por_pagina", "25"))
    except (TypeError, ValueError):
        return None, "Paginação inválida."
    if pagina < 1:
        return None, "A página deve ser maior ou igual a 1."
    if por_pagina not in OPCOES_POR_PAGINA:
        return None, "Itens por página deve ser 10, 25, 50 ou 100."

    return {
        "evento_id": evento_id,
        "status_evento": status_evento,
        "status_partida": status_partida,
        "data_inicio": datas["data_inicio"],
        "data_fim": datas["data_fim"],
        "ordenacao": ordenacao,
        "pagina": pagina,
        "por_pagina": por_pagina
    }, None


def _duracao_relatorio(registro):
    fim = registro["encerrada_em"] if registro["status"] == "encerrada" else None
    if registro["status"] == "encerrada" and not fim:
        app.logger.warning("Partida %s encerrada sem data final.", registro["id"])
        return None
    try:
        inicio_data = datetime.fromisoformat(registro["criada_em"])
        fim_data = datetime.fromisoformat(fim) if fim else datetime.now().astimezone()
        if inicio_data.tzinfo is None:
            inicio_data = inicio_data.astimezone()
        if fim_data.tzinfo is None:
            fim_data = fim_data.astimezone()
        segundos = int((fim_data - inicio_data).total_seconds())
        if segundos < 0:
            raise ValueError("duração negativa")
        return segundos
    except (TypeError, ValueError):
        app.logger.warning(
            "Datas inválidas na partida %s: %r / %r.",
            registro["id"], registro["criada_em"], fim
        )
        return None


def formatar_duracao_relatorio(segundos):
    if segundos is None:
        return "Não disponível"
    dias, resto = divmod(int(segundos), 86400)
    horas, resto = divmod(resto, 3600)
    minutos, segundos = divmod(resto, 60)
    partes = []
    if dias:
        partes.append(f"{dias}d")
    if horas or dias:
        partes.append(f"{horas}h")
    if minutos or horas or dias:
        partes.append(f"{minutos}min")
    partes.append(f"{segundos}s")
    return " ".join(partes)


def _referencia_extrema(registros, chave, maior=True):
    validos = [item for item in registros if item[chave] is not None]
    if not validos:
        return None
    escolhido = (max if maior else min)(validos, key=lambda item: item[chave])
    return {
        "id": escolhido["id"],
        "nome": escolhido["nome"],
        "valor": escolhido[chave]
    }


def preparar_relatorio(resultado, filtros, evento_especifico=None):
    todos = resultado["todos"]
    agora = datetime.now().astimezone()
    for item in todos:
        item["duracao_segundos"] = _duracao_relatorio(item)
        item["duracao_formatada"] = formatar_duracao_relatorio(
            item["duracao_segundos"]
        )
        item["criada_em_formatada"] = formatar_data_hora(item["criada_em"])
        item["encerrada_em_formatada"] = formatar_data_hora(item["encerrada_em"])
    por_id = {item["id"]: item for item in todos}
    registros = [por_id[item["id"]] for item in resultado["registros"]]

    eventos_considerados = resultado.get("eventos_considerados", [])
    eventos_ids = {
        item["id"] for item in eventos_considerados
    } or {item["evento_id"] for item in todos}
    if evento_especifico is not None:
        eventos_ids.add(evento_especifico["id"])
    numeros = [item["quantidade_numeros"] for item in todos]
    encerradas_validas = [
        item for item in todos
        if item["status"] == "encerrada"
        and item["duracao_segundos"] is not None
    ]
    duracoes = [item["duracao_segundos"] for item in encerradas_validas]
    eventos_ativos = {
        item["id"] for item in eventos_considerados if item["status"] == "ativo"
    } or {
        item["evento_id"] for item in todos if item["evento_status"] == "ativo"
    }
    eventos_encerrados = eventos_ids - eventos_ativos
    if evento_especifico is not None and not todos:
        (eventos_ativos if evento_especifico["status"] == "ativo"
         else eventos_encerrados).add(evento_especifico["id"])

    por_evento = {}
    for item in todos:
        resumo = por_evento.setdefault(item["evento_id"], {
            "id": item["evento_id"],
            "nome": item["evento_nome"],
            "partidas": 0,
            "numeros": 0
        })
        resumo["partidas"] += 1
        resumo["numeros"] += item["quantidade_numeros"]
    evento_mais_partidas = max(
        por_evento.values(), key=lambda item: item["partidas"], default=None
    )
    evento_mais_numeros = max(
        por_evento.values(), key=lambda item: item["numeros"], default=None
    )

    datas_validas = []
    for item in todos:
        try:
            datas_validas.append(datetime.fromisoformat(item["criada_em"]))
        except (TypeError, ValueError):
            pass
    intervalo_dias = (
        (max(datas_validas) - min(datas_validas)).days
        if len(datas_validas) > 1 else 0
    )
    granularidade = "mensal" if intervalo_dias > 120 else "diária"
    temporal = Counter()
    for valor in datas_validas:
        chave = valor.strftime("%Y-%m" if granularidade == "mensal" else "%Y-%m-%d")
        temporal[chave] += 1

    faixas = Counter({
        "Até 1 minuto": 0,
        "1–10 minutos": 0,
        "10–60 minutos": 0,
        "1–6 horas": 0,
        "6–24 horas": 0,
        "Mais de 1 dia": 0
    })
    for valor in duracoes:
        if valor <= 60:
            faixa = "Até 1 minuto"
        elif valor <= 600:
            faixa = "1–10 minutos"
        elif valor <= 3600:
            faixa = "10–60 minutos"
        elif valor <= 21600:
            faixa = "1–6 horas"
        elif valor <= 86400:
            faixa = "6–24 horas"
        else:
            faixa = "Mais de 1 dia"
        faixas[faixa] += 1

    indicadores = {
        "total_eventos": len(eventos_ids),
        "eventos_ativos": len(eventos_ativos),
        "eventos_encerrados": len(eventos_encerrados),
        "total_partidas": len(todos),
        "partidas_ativas": sum(i["status"] == "ativa" for i in todos),
        "partidas_encerradas": sum(i["status"] == "encerrada" for i in todos),
        "total_numeros": sum(numeros),
        "media_numeros": round(sum(numeros) / len(numeros), 2) if numeros else 0,
        "min_numeros": min(numeros, default=0),
        "max_numeros": max(numeros, default=0),
        "media_duracao": round(sum(duracoes) / len(duracoes)) if duracoes else None,
        "min_duracao": min(duracoes, default=None),
        "max_duracao": max(duracoes, default=None),
        "evento_mais_partidas": evento_mais_partidas,
        "evento_mais_numeros": evento_mais_numeros,
        "partida_mais_numeros": _referencia_extrema(
            todos, "quantidade_numeros"
        ),
        "partida_mais_longa": _referencia_extrema(
            encerradas_validas, "duracao_segundos"
        ),
        "ultima_partida": (
            max(todos, key=lambda item: (item["criada_em"], item["id"]))
            if todos else None
        )
    }
    for campo in ("media_duracao", "min_duracao", "max_duracao"):
        indicadores[f"{campo}_formatada"] = formatar_duracao_relatorio(
            indicadores[campo]
        )

    return {
        "registros": registros,
        "todos": todos,
        "indicadores": indicadores,
        "graficos": {
            "partidas_evento": list(por_evento.values()),
            "numeros_partida": [
                {"id": i["id"], "nome": i["nome"], "valor": i["quantidade_numeros"]}
                for i in todos
            ],
            "temporal": [
                {"rotulo": chave, "valor": valor}
                for chave, valor in sorted(temporal.items())
            ],
            "granularidade": granularidade,
            "duracoes": [
                {"rotulo": chave, "valor": valor} for chave, valor in faixas.items()
            ]
        },
        "filtros": filtros,
        "gerado_em": formatar_data_hora(agora.isoformat())
    }


def _query_filtros(filtros, **substituicoes):
    valores = {
        "evento_id": filtros["evento_id"],
        "status_evento": filtros["status_evento"],
        "status_partida": filtros["status_partida"],
        "data_inicio": filtros["data_inicio"],
        "data_fim": filtros["data_fim"],
        "ordenacao": filtros["ordenacao"],
        "pagina": filtros["pagina"],
        "por_pagina": filtros["por_pagina"]
    }
    valores.update(substituicoes)
    return urlencode(valores)


def criar_nome_relatorio_evento(evento):
    nome = unicodedata.normalize("NFKD", evento["nome"])
    nome = nome.encode("ascii", "ignore").decode("ascii")
    nome = re.sub(r"[^a-zA-Z0-9]+", "-", nome).strip("-").lower()[:60]
    sufixo = f"-{nome}" if nome else ""
    return f"relatorio-evento-{evento['id']}{sufixo}.csv"


def resposta_csv_relatorio(relatorio, nome_arquivo, titulo):
    arquivo = io.StringIO(newline="")
    escritor = csv.writer(arquivo, delimiter=";", lineterminator="\r\n")
    escritor.writerow([proteger_celula_csv(titulo)])
    escritor.writerow(["Gerado em", relatorio["gerado_em"]])
    escritor.writerow([])
    escritor.writerow(["Filtros"])
    for chave in (
        "evento_id", "status_evento", "status_partida",
        "data_inicio", "data_fim", "ordenacao"
    ):
        escritor.writerow([chave, proteger_celula_csv(relatorio["filtros"][chave])])
    escritor.writerow([])
    escritor.writerow(["Indicadores"])
    for chave, valor in relatorio["indicadores"].items():
        if isinstance(valor, dict):
            valor = valor.get("nome", "")
        escritor.writerow([chave, proteger_celula_csv(valor)])
    escritor.writerow([])
    escritor.writerow([
        "ID partida", "Partida", "Status partida", "ID evento", "Evento",
        "Status evento", "Início", "Fim", "Duração", "Quantidade",
        "Primeiro número", "Último número"
    ])
    for item in relatorio["todos"]:
        escritor.writerow([
            item["id"], proteger_celula_csv(item["nome"]), item["status"],
            item["evento_id"], proteger_celula_csv(item["evento_nome"]),
            item["evento_status"], item["criada_em"], item["encerrada_em"] or "",
            item["duracao_formatada"], item["quantidade_numeros"],
            item["primeiro_numero"] if item["primeiro_numero"] is not None else "",
            item["ultimo_numero"] if item["ultimo_numero"] is not None else ""
        ])
    resposta = Response(
        arquivo.getvalue().encode("utf-8-sig"),
        content_type="text/csv; charset=utf-8"
    )
    resposta.headers["Content-Disposition"] = f'attachment; filename="{nome_arquivo}"'
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    return resposta


def resposta_erro(mensagem, codigo):
    return jsonify({
        "status": "erro",
        "mensagem": mensagem
    }), codigo


def resposta_erro_banco():
    return resposta_erro(
        "Não foi possível concluir a operação.",
        500
    )


inicializar_banco(app.config["DATABASE"])


# =====================================
# TELA DO OPERADOR
# =====================================

@app.route("/")
def index():
    try:
        configuracoes = obter_configuracoes(app.config["DATABASE"])
        evento = obter_evento_ativo(app.config["DATABASE"])
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar as configurações do operador.")
        return render_template(
            "index.html",
            configuracoes=None,
            evento=None
        ), 500

    return render_template(
        "index.html",
        configuracoes=configuracoes,
        evento=evento
    )


# =====================================
# TELA DA TV
# =====================================

@app.route("/tv")
def tv():
    return render_template("tv.html")


# =====================================
# DASHBOARD ADMINISTRATIVO
# =====================================

@app.route("/dashboard")
def dashboard():
    try:
        estatisticas = preparar_dashboard(
            obter_estatisticas_dashboard(app.config["DATABASE"])
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar o dashboard.")
        return render_template(
            "dashboard.html",
            estatisticas=None,
            mensagem_erro="Não foi possível carregar o dashboard."
        ), 500

    return render_template(
        "dashboard.html",
        estatisticas=estatisticas,
        mensagem_erro=None
    )


@app.route("/dashboard/dados")
def dados_dashboard():
    try:
        estatisticas = preparar_dashboard(
            obter_estatisticas_dashboard(app.config["DATABASE"])
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao atualizar os dados do dashboard.")
        return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "dados": estatisticas
    })


# =====================================
# GESTÃO DE EVENTOS
# =====================================

@app.route("/eventos")
def eventos():
    try:
        registros = listar_eventos(app.config["DATABASE"])
    except sqlite3.Error:
        app.logger.exception("Falha ao listar os eventos.")
        return render_template(
            "eventos.html",
            eventos=[],
            mensagem_erro="Não foi possível carregar os eventos."
        ), 500

    for evento in registros:
        evento["criado_em_formatado"] = formatar_data_hora(
            evento["criado_em"]
        )
        evento["encerrado_em_formatado"] = formatar_data_hora(
            evento["encerrado_em"]
        )

    return render_template(
        "eventos.html",
        eventos=registros,
        mensagem_erro=None
    )


@app.route("/eventos/criar", methods=["POST"])
def criar_evento():
    if not request.is_json:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    try:
        dados_recebidos = request.get_json()
    except BadRequest:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    dados_validados, erro = validar_evento(dados_recebidos)
    if erro:
        return resposta_erro(erro, 400)

    try:
        estado = encerrar_evento_e_criar_novo(
            app.config["DATABASE"],
            dados_validados["nome"],
            dados_validados["descricao"]
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao criar um novo evento.")
        return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "mensagem": "Novo evento iniciado com sucesso.",
        "dados": montar_estado(estado)
    })


@app.route("/eventos/<int:evento_id>")
def detalhes_evento(evento_id):
    try:
        detalhes = obter_detalhes_evento(
            app.config["DATABASE"],
            evento_id
        )
    except sqlite3.Error:
        app.logger.exception(
            "Falha ao consultar os detalhes do evento %s.",
            evento_id
        )
        return render_template(
            "detalhes_evento.html",
            detalhes=None,
            mensagem_erro="Não foi possível carregar este evento."
        ), 500

    if detalhes is None:
        return render_template(
            "detalhes_evento.html",
            detalhes=None,
            mensagem_erro="Evento não encontrado."
        ), 404

    detalhes["evento"]["criado_em_formatado"] = formatar_data_hora(
        detalhes["evento"]["criado_em"]
    )
    detalhes["evento"]["encerrado_em_formatado"] = formatar_data_hora(
        detalhes["evento"]["encerrado_em"]
    )
    for partida in detalhes["partidas"]:
        partida["criada_em_formatada"] = formatar_data_hora(
            partida["criada_em"]
        )
        partida["encerrada_em_formatada"] = formatar_data_hora(
            partida["encerrada_em"]
        )

    return render_template(
        "detalhes_evento.html",
        detalhes=detalhes,
        mensagem_erro=None
    )


# =====================================
# CENTRAL DE CONFIGURAÇÕES
# =====================================

@app.route("/configuracoes")
def configuracoes():
    try:
        dados_configuracoes = obter_configuracoes(app.config["DATABASE"])
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar a Central de Configurações.")
        return render_template(
            "configuracoes.html",
            configuracoes=None,
            mensagem_erro="Não foi possível carregar as configurações."
        ), 500

    return render_template(
        "configuracoes.html",
        configuracoes=dados_configuracoes,
        mensagem_erro=None
    )


@app.route("/configuracoes/dados")
def dados_configuracoes():
    try:
        dados = obter_configuracoes(app.config["DATABASE"])
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar as configurações.")
        return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "dados": dados
    })


@app.route("/configuracoes/salvar", methods=["POST"])
def salvar_dados_configuracoes():
    if not request.is_json:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    try:
        dados_recebidos = request.get_json()
    except BadRequest:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    dados_validados, erro = validar_configuracoes(dados_recebidos)

    if erro:
        return resposta_erro(erro, 400)

    try:
        dados_salvos = salvar_configuracoes(
            app.config["DATABASE"],
            dados_validados
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao salvar as configurações.")
        return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "mensagem": "Configurações salvas com sucesso.",
        "dados": dados_salvos
    })


# =====================================
# HISTÓRICO DE PARTIDAS
# =====================================

@app.route("/historico")
def historico():
    evento_id_texto = request.args.get("evento_id")

    try:
        if evento_id_texto is None:
            evento = obter_evento_ativo(app.config["DATABASE"])
        else:
            if not evento_id_texto.isdigit() or int(evento_id_texto) < 1:
                return render_template(
                    "historico.html",
                    partidas=[],
                    evento=None,
                    mensagem_erro="Identificador de evento inválido."
                ), 400
            evento = obter_evento_por_id(
                app.config["DATABASE"],
                int(evento_id_texto)
            )
            if evento is None:
                return render_template(
                    "historico.html",
                    partidas=[],
                    evento=None,
                    mensagem_erro="Evento não encontrado."
                ), 404

        partidas = listar_partidas(
            app.config["DATABASE"],
            evento["id"]
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao listar o histórico de partidas.")
        return render_template(
            "historico.html",
            partidas=[],
            evento=None,
            mensagem_erro="Não foi possível carregar o histórico."
        ), 500

    return render_template(
        "historico.html",
        partidas=partidas,
        evento=evento,
        mensagem_erro=None
    )


@app.route("/historico/<int:partida_id>")
def detalhes_partida(partida_id):
    try:
        detalhes = obter_detalhes_partida(
            app.config["DATABASE"],
            partida_id
        )
    except sqlite3.Error:
        app.logger.exception(
            "Falha ao consultar detalhes da partida %s.",
            partida_id
        )
        return render_template(
            "detalhes_partida.html",
            detalhes=None,
            mensagem_erro="Não foi possível carregar esta partida."
        ), 500

    if detalhes is None:
        return render_template(
            "detalhes_partida.html",
            detalhes=None,
            mensagem_erro="Partida não encontrada."
        ), 404

    preparar_detalhes(detalhes)

    return render_template(
        "detalhes_partida.html",
        detalhes=detalhes,
        mensagem_erro=None
    )


@app.route("/historico/<int:partida_id>/exportar.csv")
def exportar_partida_csv(partida_id):
    try:
        detalhes = obter_detalhes_partida(
            app.config["DATABASE"],
            partida_id
        )
    except sqlite3.Error:
        app.logger.exception(
            "Falha ao exportar a partida %s em CSV.",
            partida_id
        )
        return Response(
            "Não foi possível gerar a exportação.",
            status=500,
            content_type="text/plain; charset=utf-8"
        )

    if detalhes is None:
        return Response(
            "Partida não encontrada.",
            status=404,
            content_type="text/plain; charset=utf-8"
        )

    preparar_detalhes(detalhes)
    partida = detalhes["partida"]
    ultimo = (
        f"{detalhes['ultima_letra']}-{detalhes['ultimo_numero']}"
        if detalhes["ultimo_numero"] is not None
        else "Nenhum"
    )

    arquivo = io.StringIO(newline="")
    escritor = csv.writer(
        arquivo,
        delimiter=";",
        lineterminator="\r\n"
    )
    escritor.writerow([
        "Nome da partida",
        proteger_celula_csv(partida["nome"])
    ])
    escritor.writerow([
        "Evento",
        proteger_celula_csv(detalhes["evento"]["nome"])
    ])
    escritor.writerow(["ID do evento", detalhes["evento"]["id"]])
    escritor.writerow(["Status", partida["status"].capitalize()])
    escritor.writerow(["Início", detalhes["criada_em_formatada"]])
    escritor.writerow([
        "Encerramento",
        detalhes["encerrada_em_formatada"] or "Em andamento"
    ])
    escritor.writerow([
        "Quantidade de números",
        detalhes["quantidade_numeros"]
    ])
    escritor.writerow(["Último número", ultimo])
    escritor.writerow([])
    escritor.writerow(["Ordem", "Letra", "Número", "Chamado em"])

    for numero in detalhes["numeros"]:
        escritor.writerow([
            numero["ordem"],
            numero["letra"],
            numero["numero"],
            numero["chamado_em_formatado"]
        ])

    resposta = Response(
        arquivo.getvalue().encode("utf-8-sig"),
        content_type="text/csv; charset=utf-8"
    )
    resposta.headers["Content-Disposition"] = (
        f'attachment; filename="{criar_nome_csv(partida, detalhes["evento"])}"'
    )
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    return resposta


@app.route("/historico/<int:partida_id>/imprimir")
def imprimir_partida(partida_id):
    try:
        detalhes = obter_detalhes_partida(
            app.config["DATABASE"],
            partida_id
        )
    except sqlite3.Error:
        app.logger.exception(
            "Falha ao preparar a impressão da partida %s.",
            partida_id
        )
        return render_template(
            "imprimir_partida.html",
            detalhes=None,
            mensagem_erro="Não foi possível carregar esta partida.",
            gerado_em=formatar_data_hora(
                datetime.now().astimezone().isoformat()
            )
        ), 500

    if detalhes is None:
        return render_template(
            "imprimir_partida.html",
            detalhes=None,
            mensagem_erro="Partida não encontrada.",
            gerado_em=formatar_data_hora(
                datetime.now().astimezone().isoformat()
            )
        ), 404

    preparar_detalhes(detalhes)
    return render_template(
        "imprimir_partida.html",
        detalhes=detalhes,
        mensagem_erro=None,
        gerado_em=formatar_data_hora(
            datetime.now().astimezone().isoformat()
        )
    )


# =====================================
# RELATÓRIOS E ANÁLISES
# =====================================

def carregar_relatorio(evento_forcado=None, todos=False):
    filtros, erro = validar_filtros_relatorio(request.args, evento_forcado)
    if erro:
        return None, None, erro
    evento = None
    if evento_forcado is not None:
        evento = obter_evento_por_id(app.config["DATABASE"], evento_forcado)
        if evento is None:
            return None, None, "Evento não encontrado."
    bruto = consultar_relatorio(
        app.config["DATABASE"],
        filtros,
        filtros["pagina"],
        filtros["por_pagina"],
        carregar_todos=todos
    )
    total_paginas = max(
        1,
        (bruto["total"] + filtros["por_pagina"] - 1) // filtros["por_pagina"]
    )
    if bruto["total"] and filtros["pagina"] > total_paginas:
        return None, None, "Página fora do intervalo disponível."
    relatorio = preparar_relatorio(bruto, filtros, evento)
    relatorio["paginacao"] = {
        "pagina": filtros["pagina"],
        "por_pagina": filtros["por_pagina"],
        "total": bruto["total"],
        "total_paginas": total_paginas,
        "anterior": (
            _query_filtros(filtros, pagina=filtros["pagina"] - 1)
            if filtros["pagina"] > 1 else None
        ),
        "proxima": (
            _query_filtros(filtros, pagina=filtros["pagina"] + 1)
            if filtros["pagina"] < total_paginas else None
        )
    }
    relatorio["query_string"] = _query_filtros(filtros)
    return relatorio, evento, None


@app.route("/relatorios")
def relatorios():
    try:
        relatorio, _, erro = carregar_relatorio()
        eventos_disponiveis = listar_eventos_para_relatorio(
            app.config["DATABASE"]
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar a central de relatórios.")
        return render_template(
            "relatorios.html", relatorio=None, eventos=[],
            mensagem_erro="Não foi possível carregar os relatórios."
        ), 500
    if erro:
        return render_template(
            "relatorios.html", relatorio=None,
            eventos=eventos_disponiveis, mensagem_erro=erro
        ), 400
    return render_template(
        "relatorios.html", relatorio=relatorio,
        eventos=eventos_disponiveis, mensagem_erro=None
    )


@app.route("/relatorios/dados")
def dados_relatorios():
    try:
        relatorio, _, erro = carregar_relatorio()
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar dados dos relatórios.")
        return resposta_erro_banco()
    if erro:
        return resposta_erro(erro, 400)
    return jsonify({
        "status": "ok",
        "dados": {
            "indicadores": relatorio["indicadores"],
            "graficos": relatorio["graficos"],
            "registros": relatorio["registros"],
            "paginacao": relatorio["paginacao"],
            "filtros": relatorio["filtros"],
            "gerado_em": relatorio["gerado_em"]
        }
    })


@app.route("/relatorios/imprimir")
def imprimir_relatorios():
    try:
        relatorio, _, erro = carregar_relatorio(todos=True)
    except sqlite3.Error:
        app.logger.exception("Falha ao preparar impressão dos relatórios.")
        return render_template(
            "imprimir_relatorio.html", relatorio=None,
            mensagem_erro="Não foi possível preparar o relatório."
        ), 500
    if erro:
        return render_template(
            "imprimir_relatorio.html", relatorio=None, mensagem_erro=erro
        ), 400
    return render_template(
        "imprimir_relatorio.html", relatorio=relatorio, mensagem_erro=None
    )


@app.route("/relatorios/exportar.csv")
def exportar_relatorios_csv():
    try:
        relatorio, _, erro = carregar_relatorio(todos=True)
    except sqlite3.Error:
        app.logger.exception("Falha ao exportar os relatórios.")
        return resposta_erro_banco()
    if erro:
        return resposta_erro(erro, 400)
    return resposta_csv_relatorio(
        relatorio, "relatorio-geral-bingo-smart.csv",
        "Relatório geral - Bingo Smart"
    )


@app.route("/eventos/<int:evento_id>/relatorio")
def relatorio_evento(evento_id):
    try:
        relatorio, evento, erro = carregar_relatorio(evento_id)
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar relatório do evento %s.", evento_id)
        return render_template(
            "relatorio_evento.html", relatorio=None, evento=None,
            mensagem_erro="Não foi possível carregar o relatório."
        ), 500
    codigo = 404 if erro == "Evento não encontrado." else 400
    if erro:
        return render_template(
            "relatorio_evento.html", relatorio=None, evento=evento,
            mensagem_erro=erro
        ), codigo
    return render_template(
        "relatorio_evento.html", relatorio=relatorio,
        evento=evento, mensagem_erro=None
    )


@app.route("/eventos/<int:evento_id>/relatorio/imprimir")
def imprimir_relatorio_evento(evento_id):
    try:
        relatorio, evento, erro = carregar_relatorio(evento_id, todos=True)
    except sqlite3.Error:
        app.logger.exception("Falha ao imprimir relatório do evento %s.", evento_id)
        return render_template(
            "imprimir_relatorio_evento.html", relatorio=None, evento=None,
            mensagem_erro="Não foi possível preparar o relatório."
        ), 500
    codigo = 404 if erro == "Evento não encontrado." else 400
    if erro:
        return render_template(
            "imprimir_relatorio_evento.html", relatorio=None, evento=evento,
            mensagem_erro=erro
        ), codigo
    return render_template(
        "imprimir_relatorio_evento.html", relatorio=relatorio,
        evento=evento, mensagem_erro=None
    )


@app.route("/eventos/<int:evento_id>/relatorio/exportar.csv")
def exportar_relatorio_evento_csv(evento_id):
    try:
        relatorio, evento, erro = carregar_relatorio(evento_id, todos=True)
    except sqlite3.Error:
        app.logger.exception("Falha ao exportar relatório do evento %s.", evento_id)
        return resposta_erro_banco()
    if erro:
        return resposta_erro(erro, 404 if erro == "Evento não encontrado." else 400)
    return resposta_csv_relatorio(
        relatorio, criar_nome_relatorio_evento(evento),
        f"Relatório do evento {evento['nome']}"
    )


# =====================================
# DADOS DA PARTIDA ATIVA
# =====================================

@app.route("/dados")
def dados():
    try:
        return jsonify(obter_estado())
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar o estado do bingo.")
        return resposta_erro_banco()


# =====================================
# OPERADOR ENVIA DADOS
# =====================================

@app.route("/atualizar", methods=["POST"])
def atualizar():
    if not request.is_json:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    try:
        dados_recebidos = request.get_json()
    except BadRequest:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    if not isinstance(dados_recebidos, dict):
        return resposta_erro("O JSON deve ser um objeto.", 400)

    if "numero" not in dados_recebidos:
        return resposta_erro("O campo 'numero' é obrigatório.", 400)

    numero = dados_recebidos["numero"]

    if isinstance(numero, bool) or not isinstance(numero, int):
        return resposta_erro("O número deve ser um inteiro entre 1 e 75.", 400)

    if numero < 1 or numero > 75:
        return resposta_erro("O número deve estar entre 1 e 75.", 400)

    with app.config["LOCK_PARTIDA"]:
        if app.config["PARTIDA_PAUSADA"]:
            return resposta_erro(
                "A partida está pausada. Retome-a antes de chamar outro número.",
                423
            )

        try:
            resultado = adicionar_numero(app.config["DATABASE"], numero)
        except sqlite3.IntegrityError:
            return resposta_erro("Esse número já foi chamado.", 409)
        except sqlite3.Error:
            app.logger.exception("Falha ao adicionar número ao bingo.")
            return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "mensagem": "Número registrado com sucesso.",
        "dados": montar_estado(resultado)
    })


# =====================================
# NOVA PARTIDA
# =====================================

@app.route("/reiniciar", methods=["POST"])
def reiniciar():
    if not request.is_json:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    try:
        dados_recebidos = request.get_json()
    except BadRequest:
        return resposta_erro("O corpo da requisição deve ser JSON válido.", 400)

    if not isinstance(dados_recebidos, dict):
        return resposta_erro("O JSON deve ser um objeto.", 400)

    if "nome" not in dados_recebidos:
        return resposta_erro("O campo 'nome' é obrigatório.", 400)

    nome = dados_recebidos["nome"]

    if not isinstance(nome, str):
        return resposta_erro("O nome da partida deve ser um texto.", 400)

    nome = nome.strip()

    if not nome:
        return resposta_erro("Informe um nome para a nova partida.", 400)

    if len(nome) > 100:
        return resposta_erro(
            "O nome da partida deve ter no máximo 100 caracteres.",
            400
        )

    with app.config["LOCK_PARTIDA"]:
        try:
            resultado = encerrar_e_criar_partida(
                app.config["DATABASE"],
                nome
            )
            app.config["PARTIDA_PAUSADA"] = False
        except sqlite3.Error:
            app.logger.exception("Falha ao iniciar uma nova partida de bingo.")
            return resposta_erro_banco()

    return jsonify({
        "status": "ok",
        "mensagem": "Nova partida iniciada.",
        "dados": montar_estado(resultado)
    })


# =====================================
# DESFAZER ÚLTIMO NÚMERO
# =====================================

@app.route("/desfazer", methods=["POST"])
def desfazer():
    try:
        resultado = desfazer_ultimo_numero(app.config["DATABASE"])
    except sqlite3.Error:
        app.logger.exception("Falha ao desfazer o último número do bingo.")
        return resposta_erro_banco()

    if resultado is None:
        return resposta_erro("Não existem números para desfazer.", 400)

    return jsonify({
        "status": "ok",
        "mensagem": "Último número removido.",
        "dados": montar_estado(resultado)
    })


@app.route("/pausar", methods=["POST"])
def pausar():
    with app.config["LOCK_PARTIDA"]:
        app.config["PARTIDA_PAUSADA"] = True

    return jsonify({
        "status": "ok",
        "mensagem": "Partida pausada.",
        "dados": obter_estado()
    })


@app.route("/retomar", methods=["POST"])
def retomar():
    with app.config["LOCK_PARTIDA"]:
        app.config["PARTIDA_PAUSADA"] = False

    return jsonify({
        "status": "ok",
        "mensagem": "Partida retomada.",
        "dados": obter_estado()
    })


@app.route("/partida-atual/exportar.csv")
def exportar_partida_atual_csv():
    try:
        partida = obter_estado_partida_ativa(app.config["DATABASE"])["partida"]
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar a partida atual para exportação.")
        return Response(
            "Não foi possível gerar a exportação.", status=500,
            content_type="text/plain; charset=utf-8"
        )
    return exportar_partida_csv(partida["id"])


@app.route("/partida-atual/imprimir")
def imprimir_partida_atual():
    try:
        partida = obter_estado_partida_ativa(app.config["DATABASE"])["partida"]
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar a partida atual para impressão.")
        return resposta_erro_banco()
    return imprimir_partida(partida["id"])


# =====================================
# EXECUTAR
# =====================================

if __name__ == "__main__":
    app.run(debug=True)
