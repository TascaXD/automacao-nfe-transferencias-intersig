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
    cor: str = ''


def normalizar(texto):
    letras = unicodedata.normalize('NFD', texto.upper())
    return ' '.join(''.join(c for c in letras if not unicodedata.combining(c)).split())


def compra_sc(transacao):
    return transacao == '357'


def classificar_vendedor(nome, adicionais=()):
    nome = normalizar(nome or '')
    # F7 pode incluir código e indicador antes do nome do vendedor.
    nome = re.sub(r'^(?:\d+\s+)+', '', nome)
    if nome in adicionais or re.fullmatch(r'(?:LUCAS|SUSANA)(?:[ /]+[A-Z]+)*', nome):
        return 'CONSULTAR F8'
    if nome and re.fullmatch(r'[A-Z]+(?: [A-Z]+)*', nome):
        return 'OUTRO RESPONSÁVEL'
    return 'REVISAR'


def selecionar(grade, ler_f2, ler_f7, *, marco_confirmado=None, vendedores_confirmados=()):
    """F2 e F7 devolvem (código relido, texto completo) ou texto None em dúvida.

    O marco excepcional é o código interno de movimento confirmado pelo operador,
    válido apenas nesta consulta. Os vendedores adicionais exigem vínculo verificado.
    """
    vendedores = {'LUCAS SC', 'SUSANA'} | {normalizar(v) for v in vendedores_confirmados if v and v.strip()}
    if marco_confirmado is not None and (not isinstance(marco_confirmado, str) or not marco_confirmado.isdecimal()):
        raise ValueError('Código do marco excepcional inválido.')
    vistos = set()
    entradas = []
    anterior = date.max
    for m in grade:
        if (m.filial != '07' or not m.codigo.isdecimal() or m.codigo in vistos
                or m.dia > anterior or m.tipo not in ('E', 'S') or m.valido is None):
            raise ValueError('Confira empresa, situação, sequência e identificação dos movimentos.')
        vistos.add(m.codigo)
        anterior = m.dia
        if m.cor not in ('branca', 'roxa', 'verde'):
            raise ValueError('Cor da linha não confirmada.')
        if m.cor == 'branca' or not m.valido:
            if m.codigo == marco_confirmado:
                raise ValueError('Marco excepcional inválido ou em linha branca.')
            continue
        if (m.tipo, m.cor) not in (('E', 'roxa'), ('S', 'verde')):
            raise ValueError('Tipo de movimento incompatível com a cor da linha.')
        if m.tipo == 'E':
            if m.codigo == marco_confirmado:
                raise ValueError('Marco excepcional precisa ser uma saída para a Matriz.')
            if not m.transacao.isdecimal():
                raise ValueError('Transação da entrada não confirmada.')
            if compra_sc(m.transacao):
                entradas.append(m)
            continue
        if not m.transacao.isdecimal() or not m.cliente.isdecimal():
            raise ValueError('Saída sem rota confirmada.')
        if (m.transacao, m.cliente) != ('359', '9605'):
            if m.codigo == marco_confirmado:
                raise ValueError('Rota do marco excepcional diferente de SC → Matriz.')
            continue
        if marco_confirmado is not None:
            if m.codigo == marco_confirmado:
                marco = m
                break
            continue
        codigo, obs = ler_f2(m)
        if codigo != m.codigo or obs is None:
            raise ValueError('Observação F2 incompleta ou registro alterado.')
        if re.search(r'\bCOTACAO\b', normalizar(obs)):
            marco = m
            break
    else:
        if marco_confirmado is not None:
            raise ValueError('Marco excepcional não encontrado no período.')
        raise ValueError('Nenhuma transferência com cotação confirmada no período.')

    resultado = []
    for entrada in entradas:
        codigo, nome = ler_f7(entrada)
        if codigo != entrada.codigo:
            raise ValueError('Registro alterado em F7.')
        status = classificar_vendedor(nome, vendedores)
        resultado.append((entrada, nome, status))
    return marco, resultado
