-- 001 — Estrutura inicial do Sistema de Requisição de Materiais (RM)

CREATE TABLE setores (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL UNIQUE,
    centro_custo  TEXT    NOT NULL,
    gestor_id     INTEGER REFERENCES usuarios(id) ON DELETE SET NULL
);

CREATE TABLE usuarios (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    nome               TEXT    NOT NULL,
    email_corporativo  TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    senha_hash         TEXT    NOT NULL,
    perfil             TEXT    NOT NULL CHECK (perfil IN ('solicitante', 'aprovador', 'almoxarifado')),
    setor_id           INTEGER REFERENCES setores(id),
    ativo              INTEGER NOT NULL DEFAULT 1,
    criado_em          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE requisicoes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    numero_rm          TEXT    NOT NULL UNIQUE,
    solicitante_id     INTEGER NOT NULL REFERENCES usuarios(id),
    aprovador_id       INTEGER REFERENCES usuarios(id),
    setor_id           INTEGER NOT NULL REFERENCES setores(id),
    data_necessidade   TEXT    NOT NULL,
    urgencia           TEXT    NOT NULL CHECK (urgencia IN ('normal', 'alta', 'critica')),
    status             TEXT    NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'aprovada', 'reprovada')),
    observacao         TEXT,
    motivo_reprovacao  TEXT,
    criado_em          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    decidido_em        TEXT
);
CREATE INDEX idx_requisicoes_status ON requisicoes(status);
CREATE INDEX idx_requisicoes_setor  ON requisicoes(setor_id);
CREATE INDEX idx_requisicoes_criado ON requisicoes(criado_em);

CREATE TABLE itens_requisicao (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    requisicao_id       INTEGER NOT NULL REFERENCES requisicoes(id) ON DELETE CASCADE,
    codigo              TEXT,
    descricao_material  TEXT    NOT NULL,
    quantidade          REAL    NOT NULL CHECK (quantidade > 0),
    unidade             TEXT    NOT NULL CHECK (unidade IN ('UN', 'CX', 'KG', 'L')),
    justificativa       TEXT
);
CREATE INDEX idx_itens_requisicao ON itens_requisicao(requisicao_id);

CREATE TABLE tokens_aprovacao (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    requisicao_id   INTEGER NOT NULL REFERENCES requisicoes(id) ON DELETE CASCADE,
    destinatario_id INTEGER NOT NULL REFERENCES usuarios(id),
    token_hash      TEXT    NOT NULL UNIQUE,
    expira_em       TEXT    NOT NULL,
    usado           INTEGER NOT NULL DEFAULT 0,
    usado_em        TEXT
);
CREATE INDEX idx_tokens_requisicao ON tokens_aprovacao(requisicao_id);

-- Trilha de auditoria exibida na gaveta de detalhes
CREATE TABLE historico_requisicao (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    requisicao_id  INTEGER NOT NULL REFERENCES requisicoes(id) ON DELETE CASCADE,
    usuario_id     INTEGER REFERENCES usuarios(id),
    acao           TEXT    NOT NULL,
    detalhe        TEXT,
    criado_em      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX idx_historico_requisicao ON historico_requisicao(requisicao_id);

-- Contador anual para o número sequencial RM-AAAA-NNNN
CREATE TABLE sequencia_rm (
    ano     INTEGER PRIMARY KEY,
    ultimo  INTEGER NOT NULL
);
