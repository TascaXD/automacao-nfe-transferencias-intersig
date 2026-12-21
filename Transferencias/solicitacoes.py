"""Solicitações manuais de SC para Matriz, persistidas fora do repositório."""
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def validar_sku(sku):
    sku = str(sku).strip()
    if not re.fullmatch(r'[0-9]+', sku):
        raise ValueError('Informe o SKU interno, somente com dígitos.')
    return sku


def quantidade(valor, permitir_zero=False):
    texto = str(valor).strip().replace(',', '.')
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,4})?', texto):
        raise ValueError('Informe uma quantidade válida, com até quatro casas decimais.')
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
class CompraConfirmada:
    sku: str
    recebido: Decimal
    transferido: Decimal
    referencia: str


@dataclass(frozen=True)
class Consolidado:
    sku: str
    recebido: Decimal
    transferido: Decimal
    manual: Decimal
    referencias: tuple[str, ...]
    solicitacoes: tuple[int, ...]

    @property
    def pendente_compra(self):
        return self.recebido - self.transferido

    @property
    def total(self):
        return self.pendente_compra + self.manual


def consolidar(compras, solicitacoes):
    """Cada compra deve identificar um item de origem já conferido no Vendas."""
    valores = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0), [], []])
    vistos = set()
    for compra in compras:
        sku = validar_sku(compra.sku)
        recebido = quantidade(compra.recebido)
        transferido = quantidade(compra.transferido, permitir_zero=True)
        referencia = compra.referencia.strip()
        chave = (sku, referencia)
        if not referencia or chave in vistos or transferido > recebido:
            raise ValueError('Compra duplicada, sem referência ou com transferência superior à entrada.')
        vistos.add(chave)
        linha = valores[sku]
        linha[0] += recebido
        linha[1] += transferido
        linha[3].append(referencia)
    ids = set()
    for pedido in solicitacoes:
        sku = validar_sku(pedido.sku)
        if pedido.id in ids:
            raise ValueError('Solicitação manual duplicada.')
        ids.add(pedido.id)
        linha = valores[sku]
        linha[2] += quantidade(pedido.quantidade)
        linha[4].append(pedido.id)
    return [Consolidado(sku, recebido, transferido, manual, tuple(refs), tuple(pedidos))
            for sku, (recebido, transferido, manual, refs, pedidos) in sorted(valores.items())]


class Solicitacoes:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else (
            Path(os.environ['LOCALAPPDATA']) / 'Syma' / 'Transferencias' / 'solicitacoes.sqlite3'
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS solicitacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL,
                quantidade TEXT NOT NULL,
                observacao TEXT NOT NULL,
                data TEXT NOT NULL
            )''')

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute('SELECT id, sku, quantidade, observacao, data FROM solicitacoes ORDER BY id')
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
