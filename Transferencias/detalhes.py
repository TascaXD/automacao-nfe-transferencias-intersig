"""Extrai candidatos dos detalhes de consulta do Vendas remoto.

As coordenadas são as da janela restaurada de 1301 x 769. A cobertura da
grade só é considerada completa mediante contador explícito; uma amostra
legível não prova que todos os registros estão visíveis.
"""
from dataclasses import dataclass
from decimal import Decimal
import re

import captura as c
from remoto import numero_faturamento, faturamento_detalhe
from triagem import normalizar


@dataclass(frozen=True)
class ItemF4:
    faturamento: str
    item: str
    sku: str
    quantidade: Decimal | None

    @property
    def referencia(self):
        return f'F-{self.faturamento}/item {self.item}'


@dataclass(frozen=True)
class LeituraF4:
    itens: tuple[ItemF4, ...]
    pendencias: tuple[str, ...]
    completo: bool
    total: int | None = None
    fornecedor: str = ''


@dataclass(frozen=True)
class LeituraF8:
    pedidos: tuple[str, ...]
    pendencias: tuple[str, ...]
    completo: bool
    total: int | None = None
    fornecedor: str = ''


@dataclass(frozen=True)
class LeituraCompra:
    pedido: str
    filial: str
    fornecedor: str
    observacoes: tuple[str, str]
    pendencias: tuple[str, ...]
    completo: bool


def _texto(imagem, caixa):
    return ' '.join(w['text'] for w in c.words(imagem.crop(caixa)))


def _linhas(imagem, caixa):
    # captura.words fornece coordenadas em pixels da imagem ampliada 2x.
    return c.positioned_lines(c.words(imagem.crop(caixa)))


def _campo(linha, inicio, fim):
    return ' '.join(w['text'] for w in linha
                    if inicio <= (w['x'] + w['width'] / 2) / 2 < fim).strip()


def _identidade(imagem, faturamento, aba):
    if imagem.size != (1301, 769):
        return ['Layout de detalhe não homologado.']
    titulo = normalizar(_texto(imagem, (0, 0, 820, 32)))
    esperado = numero_faturamento(faturamento)
    if ('GERENCIADOR DE FATURAMENTOS' not in titulo or 'FILIAL SC' not in titulo
            or not esperado or faturamento_detalhe(imagem) != esperado):
        return ['Faturamento ou filial do detalhe não confirmado.']
    colunas = normalizar(_texto(imagem, (0, 210, 1260, 245)))
    exigidas = {'F4': ('ITEM', 'CODIGO', 'DESCRICAO', r'[QO]UANTIDADE'),
                'F8': ('CODIGO', 'DATA', 'PEDIDO')}
    if not all(re.search(m, colunas) for m in exigidas[aba]):
        return ['Cabeçalho da aba não reconhecido.']
    return []


def _contador(imagem, total_esperado, encontrados, pendencias):
    texto = normalizar(_texto(imagem, (0, 605, 1300, 700)))
    totais = set(int(n) for n in re.findall(r'\bQTDE\s*:\s*(\d+)\s*-', texto))
    if len(totais) > 1:
        pendencias.append('Contagem de registros ambígua.')
        return
    contador = next(iter(totais), None)
    if total_esperado is not None:
        if type(total_esperado) is not int or total_esperado < 1:
            pendencias.append('Contagem esperada inválida.')
            return
        if contador is not None and contador != total_esperado:
            pendencias.append('Contagem da tela difere da esperada.')
            return
        contador = total_esperado
    if contador is None or contador < 1:
        pendencias.append('Não foi possível comprovar o total ou o fim da grade.')
    elif contador != encontrados:
        pendencias.append('Itens ou pedidos ausentes, duplicados ou ocultos por rolagem.')
    return contador


def _fornecedor(imagem):
    # Só campos identificados explicitamente servem de evidência de fornecedor.
    linhas = _linhas(imagem, (0, 100, 1260, 209))
    valores = []
    for linha in linhas:
        texto = ' '.join(w['text'] for w in linha)
        m = re.search(r'\bFornecedor\s*:\s*(.+?)(?=\s+[\wÀ-ÿ ]{2,25}\s*:|$)', texto, re.I)
        if m and m[1].strip():
            valores.append(m[1].strip())
    return valores[0] if len(valores) == 1 else ''


def _quantidade(texto):
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,4})?', texto):
        return None
    valor = Decimal(texto.replace('.', '').replace(',', '.'))
    return valor if valor > 0 else None


def _quantidade_celula(imagem, linha, texto):
    # No layout real, a quantidade com quatro casas foi lida como dois
    # números separados por espaço. Tentar a célula inteira sem arredondar
    # ou inserir vírgula; só aceitar resultado com separador efetivamente lido.
    if not re.fullmatch(r'\d+\s+\d{1,4}', texto):
        return None
    y = 235 + round(sum((w['y'] + w['h']/2)/2 for w in linha) / len(linha))
    caixa = (500, y-10, 560, y+10)
    individual = _texto(imagem, caixa)
    if ',' not in individual or re.sub(r'\D', '', individual) != re.sub(r'\D', '', texto):
        return None
    return _quantidade(individual)


def ler_f4(imagem, faturamento, *, total_esperado=None):
    pendencias = _identidade(imagem, faturamento, 'F4')
    if pendencias:
        return LeituraF4((), tuple(pendencias), False)
    itens = []
    vistos = set()
    for linha in _linhas(imagem, (0, 235, 1260, 605)):
        item = _campo(linha, 18, 86)
        sku = _campo(linha, 86, 140)
        qtd = _campo(linha, 490, 560)
        # Linhas de descrição adicionais não são itens por si sós.
        if not item and not sku:
            continue
        if not item.isdecimal() or not sku.isdecimal():
            pendencias.append('Linha de produto com item ou SKU ilegível.')
            continue
        sequencia = int(item)
        if sequencia < 1 or sequencia in vistos:
            pendencias.append('Sequência de item inválida ou repetida.')
            continue
        vistos.add(sequencia)
        valor = _quantidade(qtd)
        if valor is None:
            valor = _quantidade_celula(imagem, linha, qtd)
        if valor is None:
            pendencias.append('Quantidade de item ilegível; SKU disponível para revisão.')
        itens.append(ItemF4(numero_faturamento(faturamento), str(sequencia), sku, valor))
    if not itens:
        pendencias.append('Nenhum item de produto legível.')
    elif [int(i.item) for i in itens] != list(range(1, len(itens) + 1)):
        pendencias.append('Sequência de itens descontínua; possível rolagem ou omissão.')
    total = _contador(imagem, total_esperado, len(itens), pendencias)
    return LeituraF4(tuple(itens), tuple(dict.fromkeys(pendencias)), not pendencias, total, _fornecedor(imagem))


def ler_f8(imagem, faturamento, *, total_esperado=None):
    pendencias = _identidade(imagem, faturamento, 'F8')
    if pendencias:
        return LeituraF8((), tuple(pendencias), False)
    pedidos = []
    for linha in _linhas(imagem, (0, 235, 1260, 605)):
        codigo = _campo(linha, 18, 102)
        data = _campo(linha, 180, 270)
        if not codigo and not data:
            continue
        if not re.fullmatch(r'\d{3,9}', codigo) or not re.fullmatch(r'\d\d/\d\d/\d{4}', data):
            pendencias.append('Linha do pedido com código ou data ilegível.')
            continue
        if codigo in pedidos:
            pendencias.append('Pedido repetido na grade; vínculo precisa de revisão.')
            continue
        pedidos.append(codigo)
    if not pedidos:
        pendencias.append('Nenhum pedido vinculado legível.')
    total = _contador(imagem, total_esperado, len(pedidos), pendencias)
    return LeituraF8(tuple(pedidos), tuple(dict.fromkeys(pendencias)), not pendencias, total, _fornecedor(imagem))


def ler_compra(imagem, pedido, *, fornecedor_esperado=None):
    pendencias = []
    filial = fornecedor = ''
    observacoes = ('', '')
    if imagem.size != (1301, 769) or not re.fullmatch(r'\d{3,9}', pedido):
        return LeituraCompra(pedido, filial, fornecedor, observacoes, ('Layout ou pedido inválido.',), False)
    titulo = normalizar(_texto(imagem, (0, 0, 820, 32)))
    if 'PEDIDOS DE COMPRA' not in titulo or 'FILIAL SC' not in titulo:
        pendencias.append('Tela ou filial da consulta de compra não confirmada.')
    total = normalizar(_texto(imagem, (1100, 614, 1287, 638)))
    if not re.search(r'\bQTDE\s*:\s*1\s*-', total):
        pendencias.append('Resultado único do pedido não confirmado.')
    # O vínculo exige que o código esteja na coluna própria, não apenas em
    # algum valor/observação da linha. Cabeçalhos faltantes bloqueiam o vínculo.
    cabecalho = c.words(imagem.crop((0, 245, 1280, 277)))
    colunas = [(normalizar(w['text']), w['x'] / 2) for w in cabecalho]
    def localizar(nome):
        xs = [x for texto, x in colunas if texto == nome]
        return xs[0] if len(xs) == 1 else None
    cod_x, filial_x, fornecedor_x = map(localizar, ('CODIGO', 'EMPRESA', 'FORNECEDOR'))
    if None in (cod_x, filial_x, fornecedor_x):
        pendencias.append('Colunas código, empresa e fornecedor não confirmadas.')
    else:
        def campo_coluna(linha, x):
            proximas = [outro for _, outro in colunas if outro > x + 12]
            fim = min(proximas, default=1280)
            return _campo(linha, max(0, x - 12), fim)
        candidatas = [l for l in _linhas(imagem, (0, 277, 1280, 330))
                      if campo_coluna(l, cod_x) == pedido]
        if len(candidatas) != 1:
            pendencias.append('Código do pedido não localizado de forma única na coluna própria.')
        else:
            filial = campo_coluna(candidatas[0], filial_x)
            fornecedor = campo_coluna(candidatas[0], fornecedor_x)
            if not re.fullmatch(r'07\s*(?:[-/|]\s*)?(?:FILIAL\s+SC)?', normalizar(filial)):
                pendencias.append('Empresa do pedido não confirmada como filial 07.')
            if not fornecedor_esperado or normalizar(fornecedor) != normalizar(fornecedor_esperado):
                pendencias.append('Fornecedor do pedido não conferido com o faturamento.')
    obs = imagem.crop((385, 638, 1280, 723))
    rotulos = [_texto(obs, (0, 3, 115, 42)), _texto(obs, (0, 43, 115, 80))]
    if not all('OBSERVA' in normalizar(t) for t in rotulos):
        pendencias.append('Rótulos das duas observações não confirmados.')
    observacoes = (_texto(obs, (115, 3, 890, 42)), _texto(obs, (115, 43, 890, 80)))
    if not all(observacoes):
        pendencias.append('Uma ou ambas as observações estão vazias ou ilegíveis.')
    return LeituraCompra(pedido, filial, fornecedor, observacoes, tuple(pendencias), not pendencias)
