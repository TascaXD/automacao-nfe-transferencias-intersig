"""Solicitações manuais de SC para Matriz, persistidas fora do repositório."""
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


def validar_sku(sku):
    sku = str(sku).strip()
    if not re.fullmatch(r'[0-9]+', sku):
        raise ValueError('Informe o SKU interno, somente com dígitos.')
    return sku


def quantidade(valor, permitir_zero=False, casas=4):
    texto = str(valor).strip().replace(',', '.')
    if not re.fullmatch(rf'[0-9]+(?:\.[0-9]{{1,{casas}}})?', texto):
        raise ValueError(f'Informe uma quantidade válida, com até {casas} casas decimais.')
    try:
        numero = Decimal(texto)
    except InvalidOperation as erro:
        raise ValueError('Quantidade inválida.') from erro
    if numero < 0 or (not permitir_zero and numero == 0):
        raise ValueError('A quantidade deve ser positiva.')
    return numero


def formatar(valor):
    texto = format(valor, 'f')
    return (texto.rstrip('0').rstrip('.') if '.' in texto else texto).replace('.', ',')


@dataclass(frozen=True)
class Solicitacao:
    id: int
    sku: str
    quantidade: Decimal
    observacao: str
    data: str


@dataclass(frozen=True)
class Lote:
    id: int
    criado_em: str
    numero_orcamento: str
    periodo: str
    itens: tuple[Solicitacao, ...]


@dataclass(frozen=True)
class CompraConfirmada:
    sku: str
    recebido: Decimal
    referencia: str
    custo_unitario: Decimal | None = None


@dataclass(frozen=True)
class Consolidado:
    sku: str
    recebido: Decimal
    manual: Decimal
    referencias: tuple[str, ...]
    solicitacoes: tuple[int, ...]
    custos_nf: tuple[Decimal, ...] = ()

    @property
    def total(self):
        return self.recebido + self.manual

    @property
    def ultimo_custo_nf(self):
        return self.custos_nf[-1] if self.custos_nf else None


def consolidar(compras, solicitacoes):
    """Cada compra deve identificar um item de origem já conferido no Vendas."""
    valores = defaultdict(lambda: [Decimal(0), Decimal(0), [], [], []])
    vistos = set()
    for compra in compras:
        sku = validar_sku(compra.sku)
        recebido = quantidade(compra.recebido)
        referencia = compra.referencia.strip()
        if not referencia or referencia in vistos:
            raise ValueError('Compra duplicada ou sem referência.')
        vistos.add(referencia)
        linha = valores[sku]
        linha[0] += recebido
        linha[2].append(referencia)
        if compra.custo_unitario is not None:
            linha[4].append(quantidade(compra.custo_unitario, casas=6))
    ids = set()
    for pedido in solicitacoes:
        sku = validar_sku(pedido.sku)
        if pedido.id in ids:
            raise ValueError('Solicitação manual duplicada.')
        ids.add(pedido.id)
        linha = valores[sku]
        linha[1] += quantidade(pedido.quantidade)
        linha[3].append(pedido.id)
    return [Consolidado(sku, recebido, manual, tuple(refs), tuple(pedidos), tuple(custos))
            for sku, (recebido, manual, refs, pedidos, custos) in sorted(valores.items())]


class Solicitacoes:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else (
            Path(os.environ['LOCALAPPDATA']) / 'Syma' / 'Transferencias' / 'solicitacoes.sqlite3'
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS lotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                numero_orcamento TEXT NOT NULL DEFAULT '',
                periodo TEXT NOT NULL DEFAULT ''
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS solicitacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL,
                quantidade TEXT NOT NULL,
                observacao TEXT NOT NULL,
                data TEXT NOT NULL,
                lote_id INTEGER
            )''')
            colunas = {row[1] for row in db.execute('PRAGMA table_info(solicitacoes)')}
            if 'lote_id' not in colunas:
                db.execute('ALTER TABLE solicitacoes ADD COLUMN lote_id INTEGER')

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                'SELECT id, sku, quantidade, observacao, data FROM solicitacoes '
                'WHERE lote_id IS NULL ORDER BY id'
            )
            return [Solicitacao(i, sku, Decimal(q), obs, dia) for i, sku, q, obs, dia in rows]

    def add(self, sku, qtd, observacao=''):
        valores = validar_sku(sku), format(quantidade(qtd), 'f'), observacao.strip()
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute('INSERT INTO solicitacoes (sku, quantidade, observacao, data) VALUES (?, ?, ?, ?)',
                                (*valores, date.today().isoformat()))
            return cursor.lastrowid

    def update(self, id, sku, qtd, observacao=''):
        valores = validar_sku(sku), format(quantidade(qtd), 'f'), observacao.strip()
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute('UPDATE solicitacoes SET sku=?, quantidade=?, observacao=? WHERE id=?',
                          (*valores, id)).rowcount != 1:
                raise ValueError('Solicitação não encontrada. Atualize a lista.')

    def delete(self, id):
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute('DELETE FROM solicitacoes WHERE id=?', (id,)).rowcount != 1:
                raise ValueError('Solicitação não encontrada. Atualize a lista.')

    def arquivar_em_lote(self, ids, numero_orcamento='', periodo=''):
        ids_unicos = tuple(dict.fromkeys(int(i) for i in ids))
        if not ids_unicos:
            return None
        placeholders = ','.join('?' for _ in ids_unicos)
        with closing(sqlite3.connect(self.path)) as db, db:
            encontrados = db.execute(
                f'SELECT id FROM solicitacoes WHERE lote_id IS NULL AND id IN ({placeholders})',
                ids_unicos,
            ).fetchall()
            if not encontrados:
                return None
            ids_validos = tuple(row[0] for row in encontrados)
            ph_validos = ','.join('?' for _ in ids_validos)
            criado_em = datetime.now().strftime('%d/%m/%Y %H:%M')
            cursor = db.execute(
                'INSERT INTO lotes (criado_em, numero_orcamento, periodo) VALUES (?, ?, ?)',
                (criado_em, str(numero_orcamento or '').strip(), str(periodo or '').strip()),
            )
            lote_id = cursor.lastrowid
            db.execute(
                f'UPDATE solicitacoes SET lote_id=? WHERE id IN ({ph_validos})',
                (lote_id, *ids_validos),
            )
            return lote_id

    def listar_lotes(self):
        with closing(sqlite3.connect(self.path)) as db:
            lotes_rows = db.execute(
                'SELECT id, criado_em, numero_orcamento, periodo FROM lotes ORDER BY id DESC'
            ).fetchall()
            itens_por_lote = defaultdict(list)
            itens_rows = db.execute(
                'SELECT lote_id, id, sku, quantidade, observacao, data FROM solicitacoes '
                'WHERE lote_id IS NOT NULL ORDER BY id'
            ).fetchall()
            for lote_id, i, sku, q, obs, dia in itens_rows:
                itens_por_lote[lote_id].append(Solicitacao(i, sku, Decimal(q), obs, dia))
            return [
                Lote(lote_id, criado_em, numero, periodo, tuple(itens_por_lote[lote_id]))
                for lote_id, criado_em, numero, periodo in lotes_rows
            ]

    def restaurar_lote(self, lote_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute('SELECT 1 FROM lotes WHERE id=?', (lote_id,)).fetchone() is None:
                raise ValueError('Lote não encontrado. Atualize a lista.')
            db.execute('UPDATE solicitacoes SET lote_id=NULL WHERE lote_id=?', (lote_id,))
            db.execute('DELETE FROM lotes WHERE id=?', (lote_id,))

    def excluir_lote(self, lote_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute('SELECT 1 FROM lotes WHERE id=?', (lote_id,)).fetchone() is None:
                raise ValueError('Lote não encontrado. Atualize a lista.')
            db.execute('DELETE FROM solicitacoes WHERE lote_id=?', (lote_id,))
            db.execute('DELETE FROM lotes WHERE id=?', (lote_id,))