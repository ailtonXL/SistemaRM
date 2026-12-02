-- 002 — Campos do formulário em papel da Oxbow (RM / SC)

-- Catálogos impressos no rodapé do formulário
CREATE TABLE locais (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo  TEXT NOT NULL UNIQUE,
    nome    TEXT NOT NULL
);

CREATE TABLE maquinas (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo  TEXT NOT NULL UNIQUE,
    nome    TEXT NOT NULL
);

CREATE TABLE equipamentos (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo  TEXT NOT NULL UNIQUE,
    nome    TEXT NOT NULL
);

INSERT INTO locais (codigo, nome) VALUES
    ('01', 'Bloco Administrativo'), ('02', 'Anexo'), ('03', 'Arquivo Inativo'), ('04', 'Jardim'),
    ('05', 'Bloco Recepção'), ('06', 'Lava Pneus'), ('07', 'Piscina'), ('08', 'Balança'),
    ('09', 'Área de Convivência'), ('10', 'Área de Descanso'), ('11', 'Subestação de Energia'),
    ('12', 'Canal'), ('13', 'ETA'), ('14', 'ETE'), ('15', 'Pátio'), ('16', 'Casa de Bombas'),
    ('17', 'Depósito de Inflamáveis'), ('18', 'Plataforma 1'), ('19', 'Plataforma 2'), ('20', 'Galpão');

INSERT INTO maquinas (codigo, nome) VALUES
    ('01', 'Volvo 220 Implemento Pipa'), ('02', 'Mini Escavadeira'), ('03', 'Dumper'), ('04', 'Misturador'),
    ('05', 'Betoneira'), ('06', 'Cortador de Grama'), ('07', 'Fiat Strada'), ('08', 'Fiat Toro'),
    ('09', 'Chevrolet S10'), ('10', 'Peneira'), ('11', 'Prancha');

INSERT INTO equipamentos (codigo, nome) VALUES
    ('01', 'Gerador Branco ETE'), ('02', 'Gerador Gasolina 5.5KVA'), ('03', 'Gerador Diesel 5.5KVA'),
    ('04', 'Lavadoras'), ('05', 'Motobombas Centrífuga'), ('06', 'Motobombas Submersa'),
    ('07', 'Parafusadeira'), ('08', 'Maquita'), ('09', 'Furadeira de Impacto'), ('10', 'Tico-Tico'),
    ('11', 'Grabs');

-- Cabeçalho do formulário
ALTER TABLE requisicoes ADD COLUMN tipo TEXT NOT NULL DEFAULT 'rm' CHECK (tipo IN ('rm', 'sc'));
ALTER TABLE requisicoes ADD COLUMN numero_os TEXT;
ALTER TABLE requisicoes ADD COLUMN numero_po TEXT;
ALTER TABLE requisicoes ADD COLUMN aplicacao TEXT;
ALTER TABLE requisicoes ADD COLUMN local_id INTEGER REFERENCES locais(id);
ALTER TABLE requisicoes ADD COLUMN maquina_id INTEGER REFERENCES maquinas(id);
ALTER TABLE requisicoes ADD COLUMN equipamento_id INTEGER REFERENCES equipamentos(id);
