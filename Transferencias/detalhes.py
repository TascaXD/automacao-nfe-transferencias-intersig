"""Extrai candidatos dos detalhes de consulta do Vendas remoto.

As áreas seguem as âncoras do layout da janela. A cobertura da
grade só é considerada completa mediante contador explícito; uma amostra
legível não prova que todos os registros estão visíveis.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from collections import Counter
from PIL import Image, ImageOps

import captura as c
from layout import Layout
from remoto import numero_faturamento, faturamento_detalhe
from triagem import normalizar


@dataclass(frozen=True)
class ItemF4:
    faturamento: str
    item: str
    sku: str
    quantidade: Decimal | None
    valor_unitario: Decimal | None = None
    total: Decimal | None = None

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
    total_produtos: Decimal | None = None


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


def _valor_monetario(texto, *, exigir_virgula=False):
    limpo = (texto or '').strip().replace('R$', '').replace(' ', '')
    if not limpo:
        return None
    if exigir_virgula and ',' not in limpo:
        return None
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,4})?', limpo):
        return None
    try:
        valor = Decimal(limpo.replace('.', '').replace(',', '.'))
    except InvalidOperation:
        return None
    return valor if valor >= 0 else None


def _colunas_f4(imagem):
    """Localiza as faixas horizontais das colunas da aba F4 pelo cabeçalho."""
    padrao = {
        'item': (18, 86),
        'codigo': (86, 140),
        'quantidade': (490, 560),
        'valor_unitario': (560, 650),
        'total': (650, 740),
    }
    try:
        palavras = c.words(imagem.crop(Layout.de(imagem).caixa((0, 210, 1260, 235), horizontal='estender', vertical='topo')))
    except Exception:
        return padrao

    encontradas = []
    for w in palavras:
        t = normalizar(w['text']).strip('"|')
        x = w['x'] / 2
        if t == 'ITEM':
            encontradas.append(('item', x))
        elif t == 'CODIGO':
            encontradas.append(('codigo', x))
        elif re.fullmatch(r'[QO]UANTIDADE', t):
            encontradas.append(('quantidade', x))
        elif t == 'VALOR':
            encontradas.append(('valor_unitario', x))
        elif t == 'TOTAL':
            encontradas.append(('total', x))
        elif t in ('DESCRICAO', 'UNID', 'UNID.', 'DESCONTO'):
            encontradas.append((f'_sep_{t}', x))

    if not encontradas:
        return padrao

    encontradas.sort(key=lambda par: par[1])
    faixas = dict(padrao)
    for idx, (nome, x) in enumerate(encontradas):
        if nome.startswith('_sep_'):
            continue
        inicio = max(0, x - 3)
        fim = 1260
        for prox_nome, prox_x in encontradas[idx + 1:]:
            if prox_x > x + 15:
                fim = prox_x - 3
                break
        faixas[nome] = (inicio, fim)
    return faixas


def _identidade(imagem, faturamento, aba):
    titulo = normalizar(_texto(imagem, (0, 0, 820, 32)))
    esperado = numero_faturamento(faturamento)
    if ('GERENCIADOR DE FATURAMENTOS' not in titulo or 'FILIAL SC' not in titulo
            or not esperado or faturamento_detalhe(imagem) != esperado):
        return ['Faturamento ou filial do detalhe não confirmado.']
    colunas = normalizar(_texto(imagem, Layout.de(imagem).caixa((0, 210, 1260, 245), horizontal='estender', vertical='topo')))
    exigidas = {'F4': ('ITEM', 'CODIGO', 'DESCRICAO', r'[QO]UANTIDADE'),
                'F8': ('CODIGO', 'DATA', 'PEDIDO')}
    if not all(re.search(m, colunas) for m in exigidas[aba]):
        return ['Cabeçalho da aba não reconhecido.']
    return []


def _contador(imagem, total_esperado, encontrados, pendencias, fim_visivel=False):
    texto = normalizar(_texto(imagem, Layout.de(imagem).caixa((0, 605, 1300, 700), horizontal='estender', vertical='baixo')))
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
    if contador is None and fim_visivel:
        return encontrados
    if contador is None or contador < 1:
        pendencias.append('Não foi possível comprovar o total ou o fim da grade.')
    elif contador != encontrados:
        pendencias.append('Itens ou pedidos ausentes, duplicados ou ocultos por rolagem.')
    return contador


def _fornecedor(imagem):
    # Só campos identificados explicitamente servem de evidência de fornecedor.
    linhas = _linhas(imagem, Layout.de(imagem).caixa((0, 100, 1260, 209), horizontal='estender', vertical='topo'))
    valores = []
    for linha in linhas:
        texto = ' '.join(w['text'] for w in linha)
        m = re.search(r'\bFornecedor\s*:\s*(.+?)(?=\s+[\wÀ-ÿ ]{2,25}\s*:|$)', texto, re.I)
        if m and m[1].strip():
            valores.append(m[1].strip())
    return valores[0] if len(valores) == 1 else ''


def codigo_fornecedor(texto):
    m = re.match(r'\s*(\d{2,7})\s*(?:[/|\-]|$|\s+[A-Z])', (texto or '').strip(), re.I)
    return m[1] if m else ''


def fornecedor_confere(a, b):
    if not a or not b:
        return False
    ca, cb = codigo_fornecedor(a), codigo_fornecedor(b)
    return ca == cb if ca and cb else normalizar(a) == normalizar(b)


def filial_sc(texto):
    return bool(re.fullmatch(r'0?7(?:\s*[-/|]\s*[A-Z ]*SC)?', normalizar(texto)))


def _fim_grade(imagem, linhas):
    if not isinstance(imagem, Image.Image):
        return False
    ultimo = max((Layout.de(imagem).topo(235) + (w['y'] + w['h']) / 2 for linha in linhas for w in linha), default=Layout.de(imagem).topo(235))
    inicio = int(ultimo) + 6
    # Área realmente vazia após o último registro, incluindo o limite
    # inferior da grade e sem a barra de rolagem.
    if inicio > Layout.de(imagem).baixo(575):
        return False
    faixa = imagem.crop((Layout.de(imagem).esquerda(25), inicio, Layout.de(imagem).direita(1248), Layout.de(imagem).baixo(617))).convert('L')
    return faixa.getextrema()[0] >= 245


def _quantidade(texto):
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,4})?', texto):
        return None
    valor = Decimal(texto.replace('.', '').replace(',', '.'))
    return valor if valor > 0 else None


def _reler_celula(imagem, linha, faixa, interpretar):
    l = Layout.de(imagem)
    y = l.topo(235) + round(sum((w['y'] + w['h'] / 2) / 2 for w in linha) / len(linha))
    x1, x2 = map(int, faixa)
    recorte = imagem.crop(l.caixa((x1 + 2, y - 7, x2 - 1, y + 6), vertical='real'))
    cinza = recorte.convert('L')
    votos = Counter()
    for variante in (recorte, ImageOps.autocontrast(cinza), cinza.point(lambda p: 255 if p > 170 else 0)):
        grande = ImageOps.expand(variante.resize((variante.width * 3, variante.height * 3)), 12, 'white')
        texto = ' '.join(w['text'] for w in c.words(grande)).strip()
        valor = interpretar(texto)
        if valor is not None:
            votos[valor] += 1
    if len(votos) == 1 and next(iter(votos.values())) >= 2:
        return next(iter(votos))
    return None


def _quantidade_celula(imagem, linha, texto, faixa_qtd=(500, 560)):
    """Re-lê a célula de quantidade usando a faixa real descoberta pelo cabeçalho."""
    if isinstance(imagem, Image.Image):
        valor = _reler_celula(imagem, linha, faixa_qtd, lambda t: _quantidade(t) if ',' in t else None)
        if valor is not None and (not texto or re.sub(r'\D', '', texto) == re.sub(r'\D', '', format(valor, 'f'))):
            return valor
    if not isinstance(imagem, Image.Image):
        if not re.fullmatch(r'\d+\s+\d{1,4}', texto):
            return None
        x1, x2 = 500, 560
    else:
        x1, x2 = int(faixa_qtd[0]), int(faixa_qtd[1])
    l = Layout.de(imagem)
    y = l.topo(235) + round(sum((w['y'] + w['h'] / 2) / 2 for w in linha) / len(linha))
    caixa = l.caixa((x1, y - 10, x2, y + 10), vertical='real')
    individual = _texto(imagem, caixa).strip()
    if ',' not in individual and isinstance(imagem, Image.Image):
        recorte = imagem.crop(l.caixa((x1, y - 12, x2, y + 8), vertical='real'))
        for variante in (recorte, ImageOps.autocontrast(recorte.convert('L'))):
            grande = ImageOps.expand(variante.resize((variante.width * 4, variante.height * 4)), 12, 'white')
            tentativa = ' '.join(w['text'] for w in c.words(grande)).strip()
            if ',' in tentativa:
                individual = tentativa
                break
    if ',' not in individual:
        return None
    digitos_linha = re.sub(r'\D', '', texto)
    digitos_celula = re.sub(r'\D', '', individual)
    if digitos_linha and digitos_celula != digitos_linha:
        return None
    return _quantidade(individual)


def ler_f4(imagem, faturamento, *, total_esperado=None):
    pendencias = _identidade(imagem, faturamento, 'F4')
    if pendencias:
        return LeituraF4((), tuple(pendencias), False)
    faixas = _colunas_f4(imagem)
    itens = []
    vistos = set()
    linhas = _linhas(imagem, Layout.de(imagem).caixa((0, 235, 1260, 605), horizontal='estender', vertical='estender'))
    for linha in linhas:
        item = _campo(linha, *faixas['item'])
        sku = _campo(linha, *faixas['codigo'])
        qtd = _campo(linha, *faixas['quantidade'])
        val_unit_txt = _campo(linha, *faixas['valor_unitario'])
        total_txt = _campo(linha, *faixas['total'])
        # Linhas de descrição adicionais não são itens por si sós.
        if not item and not sku:
            continue
        if not sku.isdecimal() and isinstance(imagem, Image.Image):
            sku = _reler_celula(imagem, linha, faixas['codigo'], lambda t: t if t.isdecimal() else None) or sku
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
            valor = _quantidade_celula(imagem, linha, qtd, faixas['quantidade'])
        if valor is None:
            pendencias.append('Quantidade de item ilegível; SKU disponível para revisão.')
        val_unit = _valor_monetario(val_unit_txt, exigir_virgula=True)
        total_item = _valor_monetario(total_txt, exigir_virgula=True)
        if isinstance(imagem, Image.Image):
            if val_unit is None:
                val_unit = _reler_celula(
                    imagem, linha, faixas['valor_unitario'],
                    lambda t: _valor_monetario(t, exigir_virgula=True),
                )
            if total_item is None:
                total_item = _reler_celula(
                    imagem, linha, faixas['total'],
                    lambda t: _valor_monetario(t, exigir_virgula=True),
                )
        itens.append(ItemF4(
            numero_faturamento(faturamento),
            str(sequencia),
            sku,
            valor,
            valor_unitario=val_unit,
            total=total_item,
        ))
    if not itens:
        pendencias.append('Nenhum item de produto legível.')
    elif [int(i.item) for i in itens] != list(range(1, len(itens) + 1)):
        pendencias.append('Sequência de itens descontínua; possível rolagem ou omissão.')
    total = _contador(imagem, total_esperado, len(itens), pendencias, _fim_grade(imagem, linhas))
    total_produtos = (
        sum((i.total for i in itens if i.total is not None), Decimal(0))
        if itens and all(i.total is not None for i in itens)
        else None
    )
    return LeituraF4(
        tuple(itens),
        tuple(dict.fromkeys(pendencias)),
        not pendencias,
        total,
        _fornecedor(imagem),
        total_produtos,
    )


def ler_f8(imagem, faturamento, *, total_esperado=None):
    pendencias = _identidade(imagem, faturamento, 'F8')
    if pendencias:
        return LeituraF8((), tuple(pendencias), False)
    pedidos = []
    linhas = _linhas(imagem, Layout.de(imagem).caixa((0, 235, 1260, 605), horizontal='estender', vertical='estender'))
    for linha in linhas:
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
    fim_visivel = _fim_grade(imagem, linhas)
    # A linha selecionada laranja do RemoteApp pode sumir ou gerar ruído no OCR geral.
    # Conferir o campo Código isolado, com dois limiares, e garantir que
    # toda a área após a primeira linha esteja visualmente vazia.
    if not pedidos and isinstance(imagem, Image.Image):
        fundo = imagem.crop(Layout.de(imagem).caixa((25, 254, 1273, 649), horizontal='estender', vertical='estender')).convert('L')
        if fundo.getextrema()[0] >= 245:
            recorte = imagem.crop(Layout.de(imagem).caixa((26, 239, 99, 252))).getchannel('R')
            if total_esperado is None and recorte.getextrema()[0] < 130:
                total_esperado = 1
            leituras = Counter()
            for limiar in (170, 180, 210):
                alto = recorte.point(lambda pixel: 255 if pixel > limiar else 0)
                alto = ImageOps.expand(alto.resize((alto.width * 4, alto.height * 4)), 12, 'white')
                texto = ' '.join(w['text'] for w in c.words(alto))
                if re.fullmatch(r'\d{3,9}', texto):
                    leituras[texto] += 1
            if len(leituras) == 1 and next(iter(leituras.values())) >= 2:
                pedidos.append(next(iter(leituras)))
                pendencias = [p for p in pendencias if p != 'Linha do pedido com código ou data ilegível.']
                fim_visivel = True
    if not pedidos and not (fim_visivel and not linhas):
        pendencias.append('Nenhum pedido vinculado legível.')
    total = _contador(imagem, total_esperado, len(pedidos), pendencias, fim_visivel)
    return LeituraF8(tuple(pedidos), tuple(dict.fromkeys(pendencias)), not pendencias, total, _fornecedor(imagem))


def ler_compra(imagem, pedido, *, fornecedor_esperado=None):
    pendencias = []
    filial = fornecedor = ''
    observacoes = ('', '')
    if not re.fullmatch(r'\d{3,9}', pedido):
        return LeituraCompra(pedido, filial, fornecedor, observacoes, ('Layout ou pedido inválido.',), False)
    titulo = normalizar(_texto(imagem, (0, 0, 820, 32)))
    if 'PEDIDOS DE COMPRA' not in titulo or 'FILIAL SC' not in titulo:
        pendencias.append('Tela ou filial da consulta de compra não confirmada.')
    total = normalizar(_texto(imagem, Layout.de(imagem).caixa((1100, 614, 1287, 638), horizontal='direita', vertical='baixo')))
    if not re.search(r'\bQTDE\s*:\s*1\s*-', total):
        pendencias.append('Resultado único do pedido não confirmado.')
    # O vínculo exige que o código esteja na coluna própria, não apenas em
    # algum valor/observação da linha. Cabeçalhos faltantes bloqueiam o vínculo.
    cabecalho = c.words(imagem.crop(Layout.de(imagem).caixa((0, 245, 1280, 277), horizontal='estender', vertical='topo')))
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
            return _campo(linha, x, fim)

        candidatas = [l for l in _linhas(imagem, Layout.de(imagem).caixa((0, 277, 1280, 330), horizontal='estender', vertical='topo'))
                      if campo_coluna(l, cod_x) == pedido]
        if len(candidatas) != 1:
            pendencias.append('Código do pedido não localizado de forma única na coluna própria.')
        else:
            filial = campo_coluna(candidatas[0], filial_x)
            fornecedor = campo_coluna(candidatas[0], fornecedor_x)
            if not filial_sc(filial):
                pendencias.append('Empresa do pedido não confirmada como filial 07.')
            if not fornecedor_confere(fornecedor, fornecedor_esperado):
                pendencias.append('Fornecedor do pedido não conferido com o faturamento.')
    obs = imagem.crop(Layout.de(imagem).observacoes_compra)
    rotulos = [_texto(obs, (0, 3, 115, 42)), _texto(obs, (0, 43, 115, 80))]
    if not all('OBSERVA' in normalizar(t) for t in rotulos):
        pendencias.append('Rótulos das duas observações não confirmados.')

    def ler_observacao(inicio, fim):
        texto = _texto(obs, (115, inicio, 890, fim))
        normal = normalizar(texto)
        if (isinstance(obs, Image.Image) and 'VENDIDO' in normal and re.search(r'\bSC\b', normal)
                and not re.search(r'\bPOR\s+SC\b', normal)):
            recorte = obs.crop((117, inicio + 1, 889, fim - 1))
            leituras = []
            for variante in (recorte, ImageOps.autocontrast(recorte.convert('L'))):
                grande = ImageOps.expand(variante.resize((variante.width * 2, variante.height * 2)), 12, 'white')
                leituras.append(' '.join(w['text'] for w in c.words(grande)))
            if all(re.search(r'\bPOR\s+SC\b', normalizar(t)) for t in leituras):
                return leituras[0]
        return texto

    observacoes = (ler_observacao(3, 42), ler_observacao(43, 80))
    if not any(observacoes):
        pendencias.append('Observações vazias ou ilegíveis.')
    elif isinstance(obs, Image.Image):
        for valor, inicio, fim in zip(observacoes, (3, 43), (42, 80)):
            if not valor and obs.crop((121, inicio + 4, 885, fim - 4)).convert('L').getextrema()[0] < 200:
                pendencias.append('Observação aparentemente vazia contém texto ou marca ilegível.')
    return LeituraCompra(pedido, filial, fornecedor, observacoes, tuple(pendencias), not pendencias)
