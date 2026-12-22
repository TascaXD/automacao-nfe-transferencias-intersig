"""Varredura de consulta da grade do Vendas remoto (layout fixo e dinâmico)."""
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, date
from PIL import ImageOps
import captura as c
from remoto import exigir, ler, cor_indicativa, numero_faturamento, faturamento_detalhe
from layout import Layout
from triagem import Movimento, normalizar, compra_sc, classificar_vendedor


@dataclass(frozen=True)
class RegistroGrade:
    indice: int
    movimento: Movimento
    faturamento: str = ''
    vendedor: str = ''
    status: str = 'REVISAR'
    fornecedor: str | None = None
    pedido_f2: str = ''
    observacao_marco: str = ''


@dataclass(frozen=True)
class ResultadoVarredura:
    marco: RegistroGrade | None
    candidatos: tuple[RegistroGrade, ...]
    pendencias: tuple[str, ...]
    saidas: tuple[RegistroGrade, ...] = ()


def _linhas_visiveis(a):
    return len(Layout.de(a).linhas_grade)


def codigo_f2(a):
    box = Layout.de(a).rodape_f2
    rodape = normalizar(ler(a, box))
    cod = re.search(r'CODIGO:\s*([0-9]+)\b', rodape)
    tipos = [x for x in ('ENTRADA', 'SAIDA') if re.search(r'\b' + x + r'\b', rodape)]
    valor = re.sub(r'ENTRADA\s*/\s*SAIDA\s*:', '', rodape)
    tipos = [x for x in tipos if re.search(r'\b' + x + r'\b', valor)]
    exigir(cod and len(tipos) == 1, 'Código ou tipo do movimento não confirmado.')
    return cod[1], 'E' if tipos[0] == 'ENTRADA' else 'S'


def cor_linha(a, y):
    return cor_indicativa(a.crop(Layout.de(a).grade), [{'y': (y - Layout.de(a).topo(200)) * 2 - 10, 'h': 20}])


def linha_ativa(a):
    """Contorno preto da célula Empresa, selecionada pela navegação."""
    l = Layout.de(a)
    candidatas = []
    for y in l.linhas_grade:
        if any(sum(a.getpixel((x, yy))[:3] == (0, 0, 0) for x in range(l.esquerda(33), l.esquerda(130))) >= 90 for yy in range(y + 4, y + 9)):
            candidatas.append(y)
    return candidatas[0] if len(candidatas) == 1 else None


def _acumular_datas(datas, imagens):
    for imagem in imagens:
        texto = ler(imagem)
        encontrados = re.findall(r'\b(\d{2})\s*[/ ]\s*(\d{2})\s*[/ ]\s*(\d{4})\b', texto)
        if len(encontrados) == 1:
            try:
                datas[datetime.strptime('/'.join(encontrados[0]), '%d/%m/%Y').date()] += 1
            except ValueError:
                pass


def _consenso_data(datas):
    if datas:
        data, votos = datas.most_common(1)[0]
        if votos >= 2 and all(n < 2 for outra, n in datas.items() if outra != data):
            return data
    return None


def _variantes_data(foco, incluir_base=True):
    cinza = ImageOps.autocontrast(foco.convert('L'))
    variantes = [foco, cinza] if incluir_base else []
    variantes.extend(
        ImageOps.expand(im.resize((im.width * 3, im.height * 3)), 12, 'white')
        for im in (
            foco,
            cinza,
            ImageOps.autocontrast(foco.getchannel('R')),
            ImageOps.autocontrast(foco.getchannel('B')),
        )
    )
    return variantes


def dia_grade(a, y):
    datas = Counter()
    foco = a.crop(Layout.de(a).caixa((225, max(Layout.de(a).topo(229), y - 11), 320, y + 11), vertical='real'))
    _acumular_datas(datas, _variantes_data(foco, incluir_base=True))
    data = _consenso_data(datas)
    if data is None and len(datas) < 2:
        recorte = a.crop(Layout.de(a).caixa((230, max(Layout.de(a).topo(229), y - 10), 320, y + 10), vertical='real'))
        _acumular_datas(datas, _variantes_data(recorte, incluir_base=False))
        data = _consenso_data(datas)
    if data is not None:
        return data
    raise ValueError('Data da linha não confirmada.')


def observacao_f2(imagem):
    palavras = c.words(imagem)
    exigir(palavras, 'Observação F2 sem texto legível; confirme a saída antes de avançar.')
    exigir(all((w['y'] + w['h']) / 2 < imagem.height - 5 for w in palavras), 'Observação F2 pode continuar após a área visível.')
    return normalizar(' '.join(w['text'] for w in palavras))


def faturamento_grade(a, y):
    texto = ler(a, Layout.de(a).caixa((155, y - 10, 325, y + 10), vertical='real'))
    m = re.match(r'\s*(\d+)\s+\d{1,2}\s*/', texto)
    if m:
        return numero_faturamento(m[1])
    recorte = a.crop(Layout.de(a).caixa((155, max(Layout.de(a).topo(229), y - 10), 236, y + 10), vertical='real'))
    votos = Counter()
    for im in (recorte, ImageOps.autocontrast(recorte.convert('L')), ImageOps.autocontrast(recorte.getchannel('R'))):
        ampliado = ImageOps.expand(im.resize((im.width * 3, im.height * 3)), 12, 'white')
        numero = numero_faturamento(ler(ampliado))
        if numero:
            votos[numero] += 1
    return next(iter(votos)) if len(votos) == 1 and next(iter(votos.values())) >= 2 else ''


def pedido_f2(a):
    texto = normalizar(ler(a, Layout.de(a).caixa((0, 635, 1295, 700), horizontal='estender', vertical='baixo')))
    match = re.search(r'\bCONTRATO\s*/\s*PEDIDO\s*:\s*(\d{3,9})\b', texto)
    return match[1] if match else ''


class Varredura:
    def __init__(self, app, inicio, fim, vendedores_confirmados=()):
        self.app = app
        self.inicio = inicio
        self.fim = fim
        self.total = None
        self.posicao = None
        self.movimentos_vistos = {}
        self.faturamentos_confirmados = {}
        self.vendedores = {'LUCAS SC', 'SUSANA'} | {normalizar(x) for x in vendedores_confirmados if x and x.strip()}

    def conferir(self, a):
        exigir(self.app.conferir_grade(a, self.inicio, self.fim) == self.total, 'Quantidade de movimentos mudou.')

    def inicio_grade(self):
        if self.total is None:
            self.total = self.app.filtros(self.inicio, self.fim)
        else:
            a = self.app.tela()
            try:
                self.conferir(a)
            except ValueError:
                titulo = normalizar(ler(a, (0, 0, 820, 32)))
                cabecalho = normalizar(ler(a, Layout.de(a).caixa((0, 100, 820, 160))))
                colunas = normalizar(ler(a, Layout.de(a).caixa((0, 210, 1260, 245), horizontal='estender')))
                exigir(
                    'GERENCIADOR DE FATURAMENTOS' in titulo
                    and 'FILIAL SC' in titulo
                    and 'FATURAMENTO' in cabecalho
                    and 'FILIAL SC' in cabecalho
                    and any(
                        all(col in colunas for col in grupo)
                        for grupo in (('VENDEDOR', 'COMISSAO'), ('CODIGO', 'DATA', 'PEDIDO'), ('ITEM', 'DESCRICAO'))
                    ),
                    'Não foi possível reconhecer a grade ou o detalhe para retornar.',
                )
                self.app.clicar(Layout.de(a).esquerda(45), Layout.de(a).baixo(714))
                a = self.app.tela()
                self.conferir(a)
        self.posicao = None
        a = self.app.tela()
        self.app.clicar(Layout.de(a).esquerda(80), Layout.de(a).topo(240))
        a = self.app.tela()
        self.conferir(a)
        for _ in range(5):
            if linha_ativa(a) == Layout.de(a).topo(240):
                break
            time.sleep(0.3)
            a = self.app.tela()
            self.conferir(a)
        exigir(linha_ativa(a) == Layout.de(a).topo(240), 'Foco da grade não confirmado antes de voltar ao início.')
        self.app.tecla(36)
        a = self.app.tela()
        self.conferir(a)
        if self.total > _linhas_visiveis(a):
            for _ in range(8):
                if a.getpixel((Layout.de(a).direita(1260), Layout.de(a).topo(230))) == (205, 205, 205) and linha_ativa(a) == Layout.de(a).topo(240):
                    break
                time.sleep(0.3)
                a = self.app.tela()
                self.conferir(a)
            exigir(a.getpixel((Layout.de(a).direita(1260), Layout.de(a).topo(230))) == (205, 205, 205), 'Início da grade não confirmado pelo indicador de rolagem.')
        exigir(linha_ativa(a) == Layout.de(a).topo(240), 'Primeira linha da grade não confirmada visualmente.')
        return a

    def selecionar(self, indice, a):
        self.conferir(a)
        vis = _linhas_visiveis(a)
        y = Layout.de(a).linhas_grade[min(indice, vis - 1)]
        if indice >= vis:
            anterior = codigo_f2(a)
            exigir(linha_ativa(a) == y, 'Linha de avanço não permaneceu selecionada.')
            self.app.tecla(40)
            a = self.app.tela()
            self.conferir(a)
            for _ in range(7):
                if codigo_f2(a) != anterior and linha_ativa(a) == y:
                    break
                time.sleep(0.3)
                a = self.app.tela()
                self.conferir(a)
            exigir(codigo_f2(a) != anterior and linha_ativa(a) == y, 'Seta de avanço não confirmou um novo movimento na linha esperada.')
        else:
            self.app.clicar(Layout.de(a).esquerda(80), y)
            a = self.app.tela()
            self.conferir(a)
            for _ in range(6):
                if linha_ativa(a) == y:
                    break
                time.sleep(0.3)
                a = self.app.tela()
                self.conferir(a)
            exigir(linha_ativa(a) == y, 'Linha selecionada não confirmada visualmente.')
        codigo, tipo = codigo_f2(a)
        self.posicao = (indice, codigo, tipo)
        return a, y, codigo, tipo

    def detalhe(self, registro, aba):
        a_atual = self.app.tela()
        l = Layout.de(a_atual)
        x = {'F4': 270, 'F7': 540, 'F8': 650}[aba]
        self.app.clicar(l.esquerda(x), l.baixo(714))
        a = self.app.tela()
        faturamento = faturamento_detalhe(a)
        esperado = registro.faturamento if aba != 'F7' else ''
        for _ in range(5):
            if faturamento and (not esperado or faturamento == esperado):
                break
            time.sleep(0.3)
            a = self.app.tela()
            faturamento = faturamento_detalhe(a)
        exigir(faturamento, 'Identificador do faturamento não confirmado no detalhe.')
        exigir(not esperado or faturamento == esperado, 'Identificador do detalhe mudou.')
        _, imagem = self.app.amostra_aba(self.inicio, self.fim, self.total, faturamento, aba)
        self.app.clicar(Layout.de(a).esquerda(45), Layout.de(a).baixo(714))
        a = self.app.tela()
        self.conferir(a)
        codigo, tipo = codigo_f2(a)
        exigir((codigo, tipo) == (registro.movimento.codigo, registro.movimento.tipo), 'Registro mudou no retorno de F2.')
        return faturamento, imagem, a

    def executar(self, progresso=lambda msg: None, vendedores_confirmados=()):
        self.vendedores.update(normalizar(v) for v in vendedores_confirmados if v and v.strip())
        candidatos = []
        pendencias = []
        vistos = set()
        marco = None
        anterior = date.max
        saidas = []
        self.movimentos_vistos.clear()
        self.faturamentos_confirmados.clear()
        try:
            inicio = datetime.strptime(self.inicio, '%d/%m/%Y').date()
            fim = datetime.strptime(self.fim, '%d/%m/%Y').date()
            a = self.inicio_grade()
            for indice in range(self.total):
                progresso(f'Conferindo movimento {indice + 1} de {self.total}')
                a, y, codigo, tipo = self.selecionar(indice, a)
                if codigo in vistos:
                    raise ValueError('Seleção repetida na grade; avanço não confirmado.')
                vistos.add(codigo)
                self.movimentos_vistos[indice] = (codigo, tipo)
                cor = cor_linha(a, y)
                exigir(cor in ('branca', 'verde', 'roxa'), 'Cor da linha selecionada não confirmada.')
                if cor == 'branca':
                    continue
                try:
                    dia = dia_grade(a, y)
                except ValueError:
                    a = self.app.tela()
                    self.conferir(a)
                    exigir(codigo_f2(a) == (codigo, tipo) and linha_ativa(a) == y, 'Movimento mudou durante a leitura da data.')
                    dia = dia_grade(a, y)
                exigir(inicio <= dia <= fim, 'Data lida fora do período consultado.')
                exigir(dia <= anterior, 'Grade fora da ordem cronológica decrescente.')
                anterior = dia
                exigir((cor, tipo) in (('roxa', 'E'), ('verde', 'S')), 'Cor e tipo de movimento divergentes.')
                trans = re.search(r'TRANSACAO:\s*([0-9]+)', normalizar(ler(a, Layout.de(a).caixa((0, 600, 480, 635), vertical='baixo'))))
                exigir(trans, 'Transação do movimento não confirmada.')
                cliente = ''
                if tipo == 'S' and trans[1] == '359':
                    cliente_texto = ler(ImageOps.autocontrast(a.crop(Layout.de(a).caixa((320, y - 10, 680, y + 10), vertical='real')).convert('L')))
                    cliente = re.search(r'\b9605\b', cliente_texto)
                    exigir(cliente, 'Destinatário da saída 359 não confirmado na grade.')
                    cliente = '9605'
                m = Movimento(codigo, dia, '07', tipo, True, trans[1], cliente, cor)
                registro = RegistroGrade(indice, m, faturamento_grade(a, y))
                if tipo == 'S':
                    if trans[1] != '359':
                        continue
                    obs = observacao_f2(self.app.recorte_f2(self.inicio, self.fim, self.total, codigo))
                    if re.search(r'\bCOTACAO\b', obs):
                        marco = RegistroGrade(indice, m, registro.faturamento, observacao_marco=obs)
                        break
                    saidas.append(registro)
                    continue
                if compra_sc(trans[1]):
                    fornecedor = re.match(r'\s*(\d+)\s*/', ler(a, Layout.de(a).caixa((320, y - 10, 680, y + 10), vertical='real')))
                    candidatos.append(
                        RegistroGrade(
                            indice,
                            m,
                            registro.faturamento,
                            fornecedor=fornecedor[1] if fornecedor else None,
                            pedido_f2=pedido_f2(a),
                        )
                    )
            exigir(marco is not None, 'Nenhuma transferência com cotação confirmada no período.')
            classificados = []
            for numero, registro in enumerate(reversed(candidatos), 1):
                progresso(f'Conferindo vendedor F7 {numero} de {len(candidatos)}')
                try:
                    imagem = self.abrir_aba(registro, 'F7')
                    fat = faturamento_detalhe(imagem)
                    exigir(fat, 'Identificador F7 não confirmado.')
                    self.faturamentos_confirmados[registro.indice] = fat
                    vendedor = ler(imagem, Layout.de(imagem).caixa((90, 239, 515, 675), vertical='estender')).strip()
                    status = classificar_vendedor(vendedor, self.vendedores)
                    classificados.append(
                        RegistroGrade(
                            registro.indice,
                            registro.movimento,
                            fat,
                            vendedor,
                            status,
                            registro.fornecedor,
                            registro.pedido_f2,
                        )
                    )
                except ValueError as erro:
                    pendencias.append(str(erro))
                    classificados.append(registro)
            candidatos = classificados
        except ValueError as erro:
            pendencias.append(str(erro))
        return ResultadoVarredura(marco, tuple(candidatos), tuple(pendencias), tuple(saidas))

    def mover_grade(self, a, atual, destino):
        passo = 1 if destino > atual else -1
        foco = linha_ativa(a)
        vis = _linhas_visiveis(a)
        if foco is None and atual in self.faturamentos_confirmados:
            esperado = self.faturamentos_confirmados[atual]
            ys = [y for y in Layout.de(a).linhas_grade if faturamento_grade(a, y) == esperado]
            if len(ys) == 1:
                foco = ys[0]
        exigir(foco is not None, 'Célula ativa não confirmada antes de mover a grade.')
        self.app.clicar(Layout.de(a).esquerda(80), foco)
        a = self.app.tela()
        self.conferir(a)
        exigir(codigo_f2(a) == self.movimentos_vistos[atual], 'Movimento mudou ao recuperar o foco.')
        for indice in range(atual + passo, destino + passo, passo):
            self.app.tecla(40 if passo == 1 else 38)
            esperado = self.movimentos_vistos[indice]
            for _ in range(8):
                a = self.app.tela()
                self.conferir(a)
                try:
                    if codigo_f2(a) == esperado and linha_ativa(a) is not None:
                        break
                except ValueError:
                    pass
                time.sleep(0.3)
            else:
                raise ValueError('Avanço ou subida não confirmou o movimento esperado.')
            self.posicao = (indice, *esperado)
        return a

    def abrir_aba(self, registro, aba):
        exigir(aba in ('F4', 'F7', 'F8'), 'Aba de leitura indisponível.')
        try:
            a = None
            atual = None
            if self.posicao is not None:
                try:
                    a = self.app.tela()
                    self.conferir(a)
                    if codigo_f2(a) == self.posicao[1:] and (self.posicao[0] <= registro.indice or self.movimentos_vistos):
                        atual = self.posicao[0]
                except ValueError:
                    pass
            if atual is None:
                a = self.inicio_grade()
                atual = -1
            vis = _linhas_visiveis(a)
            if atual == registro.indice:
                codigo, tipo = codigo_f2(a)
            elif atual in self.movimentos_vistos and registro.indice in self.movimentos_vistos:
                a = self.mover_grade(a, atual, registro.indice)
                codigo, tipo = codigo_f2(a)
            elif registro.indice < vis:
                a, _, codigo, tipo = self.selecionar(registro.indice, a)
            else:
                if atual < vis - 1:
                    a, _, codigo, tipo = self.selecionar(vis - 1, a)
                    atual = vis - 1
                for i in range(atual + 1, registro.indice + 1):
                    a, _, codigo, tipo = self.selecionar(i, a)
            exigir((codigo, tipo) == (registro.movimento.codigo, registro.movimento.tipo), 'Registro alterado na reposição.')
            _, imagem, _ = self.detalhe(registro, aba)
            return imagem
        except ValueError:
            self.posicao = None
            raise