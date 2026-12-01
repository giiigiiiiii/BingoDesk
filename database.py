import os
import sqlite3
from datetime import datetime


SCHEMA_EVENTOS = """
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL CHECK (length(trim(nome)) BETWEEN 1 AND 100),
    descricao TEXT NOT NULL DEFAULT '' CHECK (length(descricao) <= 500),
    status TEXT NOT NULL CHECK (status IN ('ativo', 'encerrado')),
    criado_em TEXT NOT NULL,
    encerrado_em TEXT,
    CHECK (
        (status = 'ativo' AND encerrado_em IS NULL)
        OR
        (status = 'encerrado' AND encerrado_em IS NOT NULL)
    )
)
"""

SCHEMA_PARTIDAS = """
CREATE TABLE IF NOT EXISTS partidas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evento_id INTEGER NOT NULL,
    nome TEXT NOT NULL,
    status TEXT NOT NULL,
    criada_em TEXT NOT NULL,
    encerrada_em TEXT,
    CHECK (status IN ('ativa', 'encerrada')),
    FOREIGN KEY (evento_id) REFERENCES eventos(id)
)
"""

SCHEMA_NUMEROS = """
CREATE TABLE IF NOT EXISTS numeros_chamados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    partida_id INTEGER NOT NULL,
    numero INTEGER NOT NULL CHECK (numero BETWEEN 1 AND 75),
    ordem INTEGER NOT NULL CHECK (ordem > 0),
    chamado_em TEXT NOT NULL,
    FOREIGN KEY (partida_id) REFERENCES partidas(id),
    UNIQUE (partida_id, numero),
    UNIQUE (partida_id, ordem)
)
"""

SCHEMA_CONFIGURACOES = """
CREATE TABLE IF NOT EXISTS configuracoes (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tempo_espera_padrao INTEGER NOT NULL
        CHECK (tempo_espera_padrao BETWEEN 0 AND 300),
    polling_operador_ms INTEGER NOT NULL
        CHECK (polling_operador_ms BETWEEN 500 AND 5000),
    polling_tv_ms INTEGER NOT NULL
        CHECK (polling_tv_ms BETWEEN 500 AND 5000),
    som_habilitado INTEGER NOT NULL CHECK (som_habilitado IN (0, 1)),
    animacao_habilitada INTEGER NOT NULL CHECK (animacao_habilitada IN (0, 1)),
    confirmar_desfazer INTEGER NOT NULL CHECK (confirmar_desfazer IN (0, 1)),
    confirmar_nova_partida INTEGER NOT NULL
        CHECK (confirmar_nova_partida IN (0, 1)),
    nome_padrao_partida TEXT NOT NULL
        CHECK (length(trim(nome_padrao_partida)) BETWEEN 1 AND 100),
    atualizado_em TEXT NOT NULL
)
"""

INDICE_EVENTO_ATIVO = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_eventos_um_ativo
ON eventos(status)
WHERE status = 'ativo'
"""

INDICE_PARTIDA_ATIVA_EVENTO = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_partidas_uma_ativa_por_evento
ON partidas(evento_id)
WHERE status = 'ativa'
"""


def _agora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def obter_conexao(caminho_banco):
    conexao = sqlite3.connect(caminho_banco, timeout=10.0)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute("PRAGMA busy_timeout = 10000")
    return conexao


def _tabela_existe(conexao, nome):
    return conexao.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (nome,)
    ).fetchone() is not None


def _colunas_tabela(conexao, nome):
    return {
        registro["name"]
        for registro in conexao.execute(f"PRAGMA table_info({nome})")
    }


def _garantir_configuracoes(conexao):
    conexao.execute(SCHEMA_CONFIGURACOES)
    conexao.execute(
        """
        INSERT OR IGNORE INTO configuracoes (
            id,
            tempo_espera_padrao,
            polling_operador_ms,
            polling_tv_ms,
            som_habilitado,
            animacao_habilitada,
            confirmar_desfazer,
            confirmar_nova_partida,
            nome_padrao_partida,
            atualizado_em
        )
        VALUES (1, 30, 1000, 1000, 1, 1, 1, 1, 'Nova Partida', ?)
        """,
        (_agora(),)
    )


def _criar_evento(conexao, nome, descricao):
    cursor = conexao.execute(
        """
        INSERT INTO eventos (
            nome,
            descricao,
            status,
            criado_em,
            encerrado_em
        )
        VALUES (?, ?, 'ativo', ?, NULL)
        """,
        (nome, descricao, _agora())
    )
    return cursor.lastrowid


def _obter_evento_ativo(conexao):
    evento = conexao.execute(
        """
        SELECT id, nome, descricao, status, criado_em, encerrado_em
        FROM eventos
        WHERE status = 'ativo'
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()

    if evento is None:
        raise sqlite3.DatabaseError("Nenhum evento ativo encontrado.")

    return evento


def _nome_padrao_partida(conexao):
    registro = conexao.execute(
        """
        SELECT nome_padrao_partida
        FROM configuracoes
        WHERE id = 1
        """
    ).fetchone()
    nome = registro["nome_padrao_partida"].strip() if registro else ""
    return nome[:100] or "Nova Partida"


def _criar_partida(conexao, evento_id, nome):
    cursor = conexao.execute(
        """
        INSERT INTO partidas (
            evento_id,
            nome,
            status,
            criada_em,
            encerrada_em
        )
        VALUES (?, ?, 'ativa', ?, NULL)
        """,
        (evento_id, nome, _agora())
    )
    return cursor.lastrowid


def _obter_partida_ativa(conexao):
    partida = conexao.execute(
        """
        SELECT
            p.id,
            p.evento_id,
            p.nome,
            p.status,
            p.criada_em,
            p.encerrada_em
        FROM partidas AS p
        JOIN eventos AS e ON e.id = p.evento_id
        WHERE p.status = 'ativa' AND e.status = 'ativo'
        ORDER BY p.id DESC
        LIMIT 1
        """
    ).fetchone()

    if partida is None:
        raise sqlite3.DatabaseError(
            "Nenhuma partida ativa no evento ativo encontrada."
        )

    return partida


def _normalizar_eventos(conexao):
    agora = _agora()
    ativos = conexao.execute(
        "SELECT id FROM eventos WHERE status = 'ativo' ORDER BY id DESC"
    ).fetchall()

    if len(ativos) > 1:
        preservado = ativos[0]["id"]
        print(
            "Inconsistência: múltiplos eventos ativos. "
            f"Evento {preservado} preservado como ativo."
        )
        conexao.execute(
            """
            UPDATE eventos
            SET status = 'encerrado',
                encerrado_em = COALESCE(encerrado_em, ?)
            WHERE status = 'ativo' AND id <> ?
            """,
            (agora, preservado)
        )
    elif not ativos:
        nome = (
            "Evento inicial"
            if conexao.execute(
                "SELECT COUNT(*) AS quantidade FROM eventos"
            ).fetchone()["quantidade"] == 0
            else "Evento atual"
        )
        descricao = (
            "Evento criado automaticamente durante a migração da Fase 9."
            if nome == "Evento inicial"
            else "Evento criado automaticamente para manter o sistema ativo."
        )
        _criar_evento(conexao, nome, descricao)

    conexao.execute(
        """
        UPDATE eventos
        SET encerrado_em = COALESCE(encerrado_em, ?)
        WHERE status = 'encerrado' AND encerrado_em IS NULL
        """,
        (agora,)
    )


def _normalizar_partidas(conexao):
    agora = _agora()
    eventos = conexao.execute(
        "SELECT id, status FROM eventos ORDER BY id"
    ).fetchall()

    for evento in eventos:
        ativas = conexao.execute(
            """
            SELECT id
            FROM partidas
            WHERE evento_id = ? AND status = 'ativa'
            ORDER BY id DESC
            """,
            (evento["id"],)
        ).fetchall()

        if evento["status"] == "encerrado" and ativas:
            conexao.execute(
                """
                UPDATE partidas
                SET status = 'encerrada',
                    encerrada_em = COALESCE(encerrada_em, ?)
                WHERE evento_id = ? AND status = 'ativa'
                """,
                (agora, evento["id"])
            )
        elif len(ativas) > 1:
            preservada = ativas[0]["id"]
            print(
                "Inconsistência: múltiplas partidas ativas no evento "
                f"{evento['id']}. Partida {preservada} preservada."
            )
            conexao.execute(
                """
                UPDATE partidas
                SET status = 'encerrada',
                    encerrada_em = COALESCE(encerrada_em, ?)
                WHERE evento_id = ?
                  AND status = 'ativa'
                  AND id <> ?
                """,
                (agora, evento["id"], preservada)
            )
        elif not ativas and evento["status"] == "ativo":
            _criar_partida(
                conexao,
                evento["id"],
                _nome_padrao_partida(conexao)
            )

    conexao.execute(
        """
        UPDATE partidas
        SET encerrada_em = COALESCE(encerrada_em, ?)
        WHERE status = 'encerrada' AND encerrada_em IS NULL
        """,
        (agora,)
    )


def _migrar_partidas_para_eventos(conexao):
    colunas = _colunas_tabela(conexao, "partidas")

    if "evento_id" in colunas:
        return

    evento = _obter_evento_ativo(conexao)
    quantidade_partidas = conexao.execute(
        "SELECT COUNT(*) AS quantidade FROM partidas"
    ).fetchone()["quantidade"]
    quantidade_numeros = (
        conexao.execute(
            "SELECT COUNT(*) AS quantidade FROM numeros_chamados"
        ).fetchone()["quantidade"]
        if _tabela_existe(conexao, "numeros_chamados")
        else 0
    )

    conexao.execute("DROP INDEX IF EXISTS idx_partidas_uma_ativa")

    if _tabela_existe(conexao, "numeros_chamados"):
        conexao.execute(
            """
            ALTER TABLE numeros_chamados
            RENAME TO numeros_chamados_eventos_legado
            """
        )

    conexao.execute(
        "ALTER TABLE partidas RENAME TO partidas_eventos_legado"
    )
    conexao.execute(SCHEMA_PARTIDAS)
    conexao.execute(SCHEMA_NUMEROS)
    conexao.execute(
        """
        INSERT INTO partidas (
            id,
            evento_id,
            nome,
            status,
            criada_em,
            encerrada_em
        )
        SELECT id, ?, nome, status, criada_em, encerrada_em
        FROM partidas_eventos_legado
        ORDER BY id
        """,
        (evento["id"],)
    )

    if _tabela_existe(conexao, "numeros_chamados_eventos_legado"):
        conexao.execute(
            """
            INSERT INTO numeros_chamados (
                id,
                partida_id,
                numero,
                ordem,
                chamado_em
            )
            SELECT id, partida_id, numero, ordem, chamado_em
            FROM numeros_chamados_eventos_legado
            ORDER BY id
            """
        )

    novas_partidas = conexao.execute(
        "SELECT COUNT(*) AS quantidade FROM partidas"
    ).fetchone()["quantidade"]
    novos_numeros = conexao.execute(
        "SELECT COUNT(*) AS quantidade FROM numeros_chamados"
    ).fetchone()["quantidade"]

    if (
        novas_partidas != quantidade_partidas
        or novos_numeros != quantidade_numeros
    ):
        raise sqlite3.DatabaseError(
            "A validação da migração de eventos detectou perda de registros."
        )

    if _tabela_existe(conexao, "numeros_chamados_eventos_legado"):
        conexao.execute("DROP TABLE numeros_chamados_eventos_legado")
    conexao.execute("DROP TABLE partidas_eventos_legado")


def _migrar_schema(conexao):
    _garantir_configuracoes(conexao)
    conexao.execute(SCHEMA_EVENTOS)
    _normalizar_eventos(conexao)

    if not _tabela_existe(conexao, "partidas"):
        conexao.execute(SCHEMA_PARTIDAS)
    else:
        _migrar_partidas_para_eventos(conexao)

    if not _tabela_existe(conexao, "numeros_chamados"):
        conexao.execute(SCHEMA_NUMEROS)

    _normalizar_eventos(conexao)
    _normalizar_partidas(conexao)
    conexao.execute(INDICE_EVENTO_ATIVO)
    conexao.execute(INDICE_PARTIDA_ATIVA_EVENTO)


def inicializar_banco(caminho_banco):
    pasta_banco = os.path.dirname(os.path.abspath(caminho_banco))
    os.makedirs(pasta_banco, exist_ok=True)
    conexao = obter_conexao(caminho_banco)

    try:
        conexao.execute("BEGIN IMMEDIATE")
        _migrar_schema(conexao)
        conexao.commit()
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def _listar_numeros(conexao, partida_id):
    registros = conexao.execute(
        """
        SELECT numero
        FROM numeros_chamados
        WHERE partida_id = ?
        ORDER BY ordem ASC, id ASC
        """,
        (partida_id,)
    ).fetchall()
    return [registro["numero"] for registro in registros]


def _estado_partida_ativa(conexao):
    evento = _obter_evento_ativo(conexao)
    partida = _obter_partida_ativa(conexao)
    return {
        "evento": dict(evento),
        "partida": dict(partida),
        "numeros": _listar_numeros(conexao, partida["id"])
    }


def obter_estado_partida_ativa(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        return _estado_partida_ativa(conexao)
    finally:
        conexao.close()


def obter_evento_ativo(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        return dict(_obter_evento_ativo(conexao))
    finally:
        conexao.close()


def obter_partida_ativa(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        return dict(_obter_partida_ativa(conexao))
    finally:
        conexao.close()


def adicionar_numero(caminho_banco, numero):
    conexao = obter_conexao(caminho_banco)
    try:
        conexao.execute("BEGIN IMMEDIATE")
        partida = _obter_partida_ativa(conexao)
        conexao.execute(
            """
            INSERT INTO numeros_chamados (
                partida_id,
                numero,
                ordem,
                chamado_em
            )
            SELECT ?, ?, COALESCE(MAX(ordem), 0) + 1, ?
            FROM numeros_chamados
            WHERE partida_id = ?
            """,
            (partida["id"], numero, _agora(), partida["id"])
        )
        estado = _estado_partida_ativa(conexao)
        conexao.commit()
        return estado
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def desfazer_ultimo_numero(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        conexao.execute("BEGIN IMMEDIATE")
        partida = _obter_partida_ativa(conexao)
        ultimo = conexao.execute(
            """
            SELECT id
            FROM numeros_chamados
            WHERE partida_id = ?
            ORDER BY ordem DESC, id DESC
            LIMIT 1
            """,
            (partida["id"],)
        ).fetchone()

        if ultimo is None:
            conexao.rollback()
            return None

        conexao.execute(
            "DELETE FROM numeros_chamados WHERE id = ? AND partida_id = ?",
            (ultimo["id"], partida["id"])
        )
        estado = _estado_partida_ativa(conexao)
        conexao.commit()
        return estado
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def encerrar_e_criar_partida(caminho_banco, nome):
    conexao = obter_conexao(caminho_banco)
    try:
        conexao.execute("BEGIN IMMEDIATE")
        evento = _obter_evento_ativo(conexao)
        partida_atual = _obter_partida_ativa(conexao)
        conexao.execute(
            """
            UPDATE partidas
            SET status = 'encerrada', encerrada_em = ?
            WHERE id = ?
              AND evento_id = ?
              AND status = 'ativa'
            """,
            (_agora(), partida_atual["id"], evento["id"])
        )
        _criar_partida(conexao, evento["id"], nome)
        estado = _estado_partida_ativa(conexao)
        conexao.commit()
        return estado
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def encerrar_evento_e_criar_novo(caminho_banco, nome, descricao):
    conexao = obter_conexao(caminho_banco)
    try:
        conexao.execute("BEGIN IMMEDIATE")
        evento_atual = _obter_evento_ativo(conexao)
        agora = _agora()
        conexao.execute(
            """
            UPDATE partidas
            SET status = 'encerrada',
                encerrada_em = COALESCE(encerrada_em, ?)
            WHERE evento_id = ? AND status = 'ativa'
            """,
            (agora, evento_atual["id"])
        )
        conexao.execute(
            """
            UPDATE eventos
            SET status = 'encerrado', encerrado_em = ?
            WHERE id = ? AND status = 'ativo'
            """,
            (agora, evento_atual["id"])
        )
        novo_evento_id = _criar_evento(conexao, nome, descricao)
        _criar_partida(
            conexao,
            novo_evento_id,
            _nome_padrao_partida(conexao)
        )
        estado = _estado_partida_ativa(conexao)
        conexao.commit()
        return estado
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def listar_eventos(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        registros = conexao.execute(
            """
            SELECT
                e.id,
                e.nome,
                e.descricao,
                e.status,
                e.criado_em,
                e.encerrado_em,
                COUNT(DISTINCT p.id) AS quantidade_partidas,
                COUNT(n.id) AS quantidade_numeros,
                (
                    SELECT ultima.nome
                    FROM partidas AS ultima
                    WHERE ultima.evento_id = e.id
                    ORDER BY ultima.id DESC
                    LIMIT 1
                ) AS ultima_partida
            FROM eventos AS e
            LEFT JOIN partidas AS p ON p.evento_id = e.id
            LEFT JOIN numeros_chamados AS n ON n.partida_id = p.id
            GROUP BY e.id
            ORDER BY e.id DESC
            """
        ).fetchall()
        return [dict(registro) for registro in registros]
    finally:
        conexao.close()


def obter_evento_por_id(caminho_banco, evento_id):
    conexao = obter_conexao(caminho_banco)
    try:
        evento = conexao.execute(
            """
            SELECT id, nome, descricao, status, criado_em, encerrado_em
            FROM eventos
            WHERE id = ?
            """,
            (evento_id,)
        ).fetchone()
        return dict(evento) if evento is not None else None
    finally:
        conexao.close()


def _consultar_partidas_evento(conexao, evento_id, limite=None):
    sql = """
        SELECT
            p.id,
            p.evento_id,
            p.nome,
            p.status,
            p.criada_em,
            p.encerrada_em,
            COUNT(n.id) AS quantidade_numeros,
            (
                SELECT ultimo.numero
                FROM numeros_chamados AS ultimo
                WHERE ultimo.partida_id = p.id
                ORDER BY ultimo.ordem DESC, ultimo.id DESC
                LIMIT 1
            ) AS ultimo_numero
        FROM partidas AS p
        LEFT JOIN numeros_chamados AS n ON n.partida_id = p.id
        WHERE p.evento_id = ?
        GROUP BY p.id
        ORDER BY p.id DESC
    """
    parametros = [evento_id]

    if limite is not None:
        sql += " LIMIT ?"
        parametros.append(limite)

    return conexao.execute(sql, parametros).fetchall()


def listar_partidas(caminho_banco, evento_id=None):
    conexao = obter_conexao(caminho_banco)
    try:
        if evento_id is None:
            evento_id = _obter_evento_ativo(conexao)["id"]
        return [
            dict(registro)
            for registro in _consultar_partidas_evento(conexao, evento_id)
        ]
    finally:
        conexao.close()


def listar_partidas_do_evento(caminho_banco, evento_id):
    return listar_partidas(caminho_banco, evento_id)


def obter_detalhes_evento(caminho_banco, evento_id):
    conexao = obter_conexao(caminho_banco)
    try:
        evento = conexao.execute(
            """
            SELECT id, nome, descricao, status, criado_em, encerrado_em
            FROM eventos
            WHERE id = ?
            """,
            (evento_id,)
        ).fetchone()

        if evento is None:
            return None

        partidas = [
            dict(registro)
            for registro in _consultar_partidas_evento(conexao, evento_id)
        ]
        quantidades = [partida["quantidade_numeros"] for partida in partidas]
        encerradas = sum(
            1 for partida in partidas if partida["status"] == "encerrada"
        )
        total_numeros = sum(quantidades)
        return {
            "evento": dict(evento),
            "partidas": partidas,
            "quantidade_partidas": len(partidas),
            "partidas_encerradas": encerradas,
            "total_numeros": total_numeros,
            "media_numeros": (
                round(total_numeros / len(partidas), 2)
                if partidas else 0
            ),
            "maior_partida": max(quantidades, default=0),
            "ultima_partida": partidas[0]["nome"] if partidas else None
        }
    finally:
        conexao.close()


def obter_detalhes_partida(caminho_banco, partida_id):
    conexao = obter_conexao(caminho_banco)
    try:
        partida = conexao.execute(
            """
            SELECT
                p.id,
                p.evento_id,
                p.nome,
                p.status,
                p.criada_em,
                p.encerrada_em,
                e.nome AS evento_nome,
                e.status AS evento_status
            FROM partidas AS p
            JOIN eventos AS e ON e.id = p.evento_id
            WHERE p.id = ?
            """,
            (partida_id,)
        ).fetchone()

        if partida is None:
            return None

        numeros = conexao.execute(
            """
            SELECT numero, ordem, chamado_em
            FROM numeros_chamados
            WHERE partida_id = ?
            ORDER BY ordem ASC, id ASC
            """,
            (partida_id,)
        ).fetchall()
        partida_dict = dict(partida)
        evento = {
            "id": partida_dict.pop("evento_id"),
            "nome": partida_dict.pop("evento_nome"),
            "status": partida_dict.pop("evento_status")
        }
        return {
            "evento": evento,
            "partida": partida_dict,
            "numeros": [dict(numero) for numero in numeros]
        }
    finally:
        conexao.close()


def _estatisticas_partidas(conexao, evento_id=None):
    filtro = "WHERE p.evento_id = ?" if evento_id is not None else ""
    parametros = (evento_id,) if evento_id is not None else ()
    return conexao.execute(
        f"""
        WITH contagens AS (
            SELECT
                p.id,
                p.status,
                COUNT(n.id) AS quantidade
            FROM partidas AS p
            LEFT JOIN numeros_chamados AS n ON n.partida_id = p.id
            {filtro}
            GROUP BY p.id
        )
        SELECT
            COUNT(*) AS total_partidas,
            COALESCE(
                SUM(CASE WHEN status = 'encerrada' THEN 1 ELSE 0 END),
                0
            ) AS partidas_encerradas,
            COALESCE(
                SUM(CASE WHEN status = 'ativa' THEN 1 ELSE 0 END),
                0
            ) AS partidas_ativas,
            COALESCE(SUM(quantidade), 0) AS total_numeros,
            COALESCE(AVG(quantidade), 0) AS media_numeros,
            COALESCE(MAX(quantidade), 0) AS maior_quantidade
        FROM contagens
        """,
        parametros
    ).fetchone()


def obter_estatisticas_dashboard(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        evento = _obter_evento_ativo(conexao)
        partida_ativa = conexao.execute(
            """
            SELECT
                p.id,
                p.evento_id,
                p.nome,
                p.status,
                p.criada_em,
                p.encerrada_em,
                COUNT(n.id) AS quantidade_numeros,
                (
                    SELECT ultimo.numero
                    FROM numeros_chamados AS ultimo
                    WHERE ultimo.partida_id = p.id
                    ORDER BY ultimo.ordem DESC, ultimo.id DESC
                    LIMIT 1
                ) AS ultimo_numero
            FROM partidas AS p
            LEFT JOIN numeros_chamados AS n ON n.partida_id = p.id
            WHERE p.evento_id = ? AND p.status = 'ativa'
            GROUP BY p.id
            ORDER BY p.id DESC
            LIMIT 1
            """,
            (evento["id"],)
        ).fetchone()

        contagens_letras = {letra: 0 for letra in "BINGO"}
        if partida_ativa is not None:
            registro = conexao.execute(
                """
                SELECT
                    SUM(CASE WHEN numero BETWEEN 1 AND 15 THEN 1 ELSE 0 END) AS B,
                    SUM(CASE WHEN numero BETWEEN 16 AND 30 THEN 1 ELSE 0 END) AS I,
                    SUM(CASE WHEN numero BETWEEN 31 AND 45 THEN 1 ELSE 0 END) AS N,
                    SUM(CASE WHEN numero BETWEEN 46 AND 60 THEN 1 ELSE 0 END) AS G,
                    SUM(CASE WHEN numero BETWEEN 61 AND 75 THEN 1 ELSE 0 END) AS O
                FROM numeros_chamados
                WHERE partida_id = ?
                """,
                (partida_ativa["id"],)
            ).fetchone()
            contagens_letras = {
                letra: registro[letra] or 0 for letra in "BINGO"
            }

        ultima_encerrada = conexao.execute(
            """
            SELECT id, nome, criada_em, encerrada_em
            FROM partidas
            WHERE evento_id = ? AND status = 'encerrada'
            ORDER BY encerrada_em DESC, id DESC
            LIMIT 1
            """,
            (evento["id"],)
        ).fetchone()
        ultimas = _consultar_partidas_evento(conexao, evento["id"], 5)

        return {
            "evento_ativo": dict(evento),
            "partida_ativa": (
                dict(partida_ativa) if partida_ativa is not None else None
            ),
            "letras": contagens_letras,
            "gerais": dict(_estatisticas_partidas(conexao, evento["id"])),
            "gerais_sistema": dict(_estatisticas_partidas(conexao)),
            "ultima_partida_encerrada": (
                dict(ultima_encerrada)
                if ultima_encerrada is not None else None
            ),
            "ultimas_partidas": [dict(partida) for partida in ultimas]
        }
    finally:
        conexao.close()


def obter_dashboard_evento(caminho_banco, evento_id):
    conexao = obter_conexao(caminho_banco)
    try:
        evento = conexao.execute(
            "SELECT * FROM eventos WHERE id = ?",
            (evento_id,)
        ).fetchone()
        if evento is None:
            return None
        return {
            "evento": dict(evento),
            "gerais": dict(_estatisticas_partidas(conexao, evento_id)),
            "ultimas_partidas": [
                dict(partida)
                for partida in _consultar_partidas_evento(
                    conexao,
                    evento_id,
                    5
                )
            ]
        }
    finally:
        conexao.close()


def _configuracoes_como_dict(registro):
    configuracoes = dict(registro)
    for campo in (
        "som_habilitado",
        "animacao_habilitada",
        "confirmar_desfazer",
        "confirmar_nova_partida"
    ):
        configuracoes[campo] = bool(configuracoes[campo])
    return configuracoes


def obter_configuracoes(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        registro = conexao.execute(
            "SELECT * FROM configuracoes WHERE id = 1"
        ).fetchone()
        if registro is None:
            raise sqlite3.DatabaseError(
                "As configurações padrão não foram inicializadas."
            )
        return _configuracoes_como_dict(registro)
    finally:
        conexao.close()


def salvar_configuracoes(caminho_banco, configuracoes):
    conexao = obter_conexao(caminho_banco)
    try:
        conexao.execute("BEGIN IMMEDIATE")
        cursor = conexao.execute(
            """
            UPDATE configuracoes
            SET
                tempo_espera_padrao = ?,
                polling_operador_ms = ?,
                polling_tv_ms = ?,
                som_habilitado = ?,
                animacao_habilitada = ?,
                confirmar_desfazer = ?,
                confirmar_nova_partida = ?,
                nome_padrao_partida = ?,
                atualizado_em = ?
            WHERE id = 1
            """,
            (
                configuracoes["tempo_espera_padrao"],
                configuracoes["polling_operador_ms"],
                configuracoes["polling_tv_ms"],
                int(configuracoes["som_habilitado"]),
                int(configuracoes["animacao_habilitada"]),
                int(configuracoes["confirmar_desfazer"]),
                int(configuracoes["confirmar_nova_partida"]),
                configuracoes["nome_padrao_partida"],
                _agora()
            )
        )
        if cursor.rowcount != 1:
            raise sqlite3.DatabaseError(
                "As configurações padrão não foram encontradas."
            )
        registro = conexao.execute(
            "SELECT * FROM configuracoes WHERE id = 1"
        ).fetchone()
        conexao.commit()
        return _configuracoes_como_dict(registro)
    except sqlite3.Error:
        conexao.rollback()
        raise
    finally:
        conexao.close()


ORDENACOES_RELATORIO = {
    "mais_recente": "p.criada_em DESC, p.id DESC",
    "mais_antigo": "p.criada_em ASC, p.id ASC",
    "maior_quantidade": "quantidade_numeros DESC, p.id DESC",
    "menor_quantidade": "quantidade_numeros ASC, p.id DESC",
    "maior_duracao": (
        "CASE WHEN julianday(COALESCE(p.encerrada_em, CURRENT_TIMESTAMP)) "
        "- julianday(p.criada_em) IS NULL THEN 1 ELSE 0 END, "
        "(julianday(COALESCE(p.encerrada_em, CURRENT_TIMESTAMP)) "
        "- julianday(p.criada_em)) DESC, p.id DESC"
    ),
    "menor_duracao": (
        "CASE WHEN julianday(COALESCE(p.encerrada_em, CURRENT_TIMESTAMP)) "
        "- julianday(p.criada_em) IS NULL THEN 1 ELSE 0 END, "
        "(julianday(COALESCE(p.encerrada_em, CURRENT_TIMESTAMP)) "
        "- julianday(p.criada_em)) ASC, p.id DESC"
    )
}


def _filtro_relatorio(filtros):
    clausulas = []
    parametros = []

    if filtros["evento_id"] == "ativo":
        clausulas.append("e.status = 'ativo'")
    elif isinstance(filtros["evento_id"], int):
        clausulas.append("e.id = ?")
        parametros.append(filtros["evento_id"])

    if filtros["status_evento"] != "todos":
        clausulas.append("e.status = ?")
        parametros.append(filtros["status_evento"])

    if filtros["status_partida"] != "todas":
        clausulas.append("p.status = ?")
        parametros.append(filtros["status_partida"])

    if filtros["data_inicio"]:
        clausulas.append("date(p.criada_em) >= date(?)")
        parametros.append(filtros["data_inicio"])

    if filtros["data_fim"]:
        clausulas.append("date(p.criada_em) <= date(?)")
        parametros.append(filtros["data_fim"])

    return (
        (" WHERE " + " AND ".join(clausulas)) if clausulas else "",
        parametros
    )


def _filtro_eventos_relatorio(filtros):
    clausulas = []
    parametros = []
    if filtros["evento_id"] == "ativo":
        clausulas.append("status = 'ativo'")
    elif isinstance(filtros["evento_id"], int):
        clausulas.append("id = ?")
        parametros.append(filtros["evento_id"])
    if filtros["status_evento"] != "todos":
        clausulas.append("status = ?")
        parametros.append(filtros["status_evento"])
    return (
        (" WHERE " + " AND ".join(clausulas)) if clausulas else "",
        parametros
    )


def listar_eventos_para_relatorio(caminho_banco):
    conexao = obter_conexao(caminho_banco)
    try:
        registros = conexao.execute(
            """
            SELECT id, nome, status, criado_em, encerrado_em
            FROM eventos
            ORDER BY criado_em DESC, id DESC
            """
        ).fetchall()
        return [dict(registro) for registro in registros]
    finally:
        conexao.close()


def consultar_relatorio(
    caminho_banco,
    filtros,
    pagina=1,
    por_pagina=25,
    carregar_todos=False
):
    filtro_sql, parametros = _filtro_relatorio(filtros)
    ordem_sql = ORDENACOES_RELATORIO[filtros["ordenacao"]]
    base = f"""
        FROM partidas AS p
        JOIN eventos AS e ON e.id = p.evento_id
        LEFT JOIN numeros_chamados AS n ON n.partida_id = p.id
        {filtro_sql}
        GROUP BY p.id, e.id
    """
    campos = """
        SELECT
            p.id,
            p.evento_id,
            p.nome,
            p.status,
            p.criada_em,
            p.encerrada_em,
            e.nome AS evento_nome,
            e.status AS evento_status,
            e.criado_em AS evento_criado_em,
            e.encerrado_em AS evento_encerrado_em,
            COUNT(n.id) AS quantidade_numeros,
            MIN(n.numero) AS menor_numero,
            MAX(n.numero) AS maior_numero,
            (
                SELECT primeiro.numero
                FROM numeros_chamados AS primeiro
                WHERE primeiro.partida_id = p.id
                ORDER BY primeiro.ordem ASC, primeiro.id ASC
                LIMIT 1
            ) AS primeiro_numero,
            (
                SELECT ultimo.numero
                FROM numeros_chamados AS ultimo
                WHERE ultimo.partida_id = p.id
                ORDER BY ultimo.ordem DESC, ultimo.id DESC
                LIMIT 1
            ) AS ultimo_numero
    """
    conexao = obter_conexao(caminho_banco)
    try:
        total = conexao.execute(
            f"SELECT COUNT(*) FROM (SELECT p.id {base})",
            parametros
        ).fetchone()[0]
        sql = f"{campos} {base} ORDER BY {ordem_sql}"
        parametros_lista = list(parametros)
        if not carregar_todos:
            sql += " LIMIT ? OFFSET ?"
            parametros_lista.extend([
                por_pagina,
                (pagina - 1) * por_pagina
            ])
        registros = conexao.execute(sql, parametros_lista).fetchall()

        # Uma única consulta agregada sustenta indicadores e gráficos sem N+1.
        todos = conexao.execute(
            f"{campos} {base} ORDER BY {ordem_sql}",
            parametros
        ).fetchall()
        eventos_considerados = []
        if (
            filtros["status_partida"] == "todas"
            and not filtros["data_inicio"]
            and not filtros["data_fim"]
        ):
            filtro_eventos, parametros_eventos = _filtro_eventos_relatorio(
                filtros
            )
            eventos_considerados = conexao.execute(
                "SELECT id, nome, status FROM eventos"
                f"{filtro_eventos} ORDER BY id",
                parametros_eventos
            ).fetchall()
        return {
            "total": total,
            "registros": [dict(registro) for registro in registros],
            "todos": [dict(registro) for registro in todos],
            "eventos_considerados": [
                dict(registro) for registro in eventos_considerados
            ]
        }
    finally:
        conexao.close()
