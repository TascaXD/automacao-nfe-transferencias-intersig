"""Triagem de movimentos já conferidos na grade de SC, do mais recente ao mais antigo."""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata


@dataclass(frozen=True)
class Movimento:
    codigo: str
    dia: date
    filial: str
    tipo: str
    valido: bool | None
    transacao: str = ''
    cliente: str = ''


def normalizar(texto):
    letras = unicodedata.normalize('NFD', texto.upper())
    return ' '.join(''.join(c for c in letras if not unicodedata.combining(c)).split())


def selecionar(grade, ler_f2, ler_f7):
    """F2 e F7 devolvem (código relido, texto completo) ou texto None em dúvida."""
    vistos = set()
    entradas = []
    anterior = date.max
    for m in grade:
        if (m.filial != '07' or not m.codigo.isdecimal() or m.codigo in vistos
                or m.dia > anterior or m.tipo not in ('E', 'S') or m.valido is None):
            raise ValueError('Confira empresa, situação, sequência e identificação dos movimentos.')
        vistos.add(m.codigo)
        anterior = m.dia
        if not m.valido:
            continue
        if m.tipo == 'E':
            entradas.append(m)
            continue
        if not m.transacao.isdecimal() or not m.cliente.isdecimal():
            raise ValueError('Saída sem rota confirmada.')
        if (m.transacao, m.cliente) != ('359', '9605'):
            continue
        codigo, obs = ler_f2(m)
        if codigo != m.codigo or obs is None:
            raise ValueError('Observação F2 incompleta ou registro alterado.')
        if re.search(r'\bCOTACAO\b', normalizar(obs)):
            marco = m
            break
    else:
        raise ValueError('Nenhuma transferência com cotação confirmada no período.')

    resultado = []
    for entrada in entradas:
        codigo, nome = ler_f7(entrada)
        if codigo != entrada.codigo:
            raise ValueError('Registro alterado em F7.')
        operador = normalizar(nome or '')
        status = 'REVISAR'
        if operador in ('LUCAS SC', 'SUSANA'):
            status = 'CONSULTAR F8'
        elif operador:
            status = 'OUTRO RESPONSÁVEL'
        resultado.append((entrada, nome, status))
    return marco, resultado
