"""Geometria do Vendas: controles fixos, painéis ancorados e grades extensíveis."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    largura: int = 1301
    altura: int = 769
    deslocamento_topo: int = 0
    deslocamento_direita: int | None = None
    deslocamento_baixo: int | None = None
    deslocamento_esquerda: int = 0

    @classmethod
    def de(cls, imagem):
        tamanho = getattr(imagem, 'size', None)
        if isinstance(tamanho, tuple) and len(tamanho) == 2:
            largura, altura = tamanho
            # As faixas verdes do próprio Vendas identificam os limites do
            # conteúdo, inclusive quando a moldura muda ao maximizar.
            if hasattr(imagem, 'getpixel'):
                verde = (0, 196, 98)
                topo = next((y for y in range(35, min(80, altura))
                             if imagem.getpixel((20, y))[:3] == verde
                             and imagem.getpixel((largura // 2, y))[:3] == verde), None)
                baixo = next((y for y in range(max(0, altura - 55), altura)
                              if imagem.getpixel((20, y))[:3] == verde), None)
                if topo is not None and baixo is not None:
                    direita = next(x for x in range(largura - 1, -1, -1)
                                   if imagem.getpixel((x, topo))[:3] == verde)
                    esquerda = next(x for x in range(largura)
                                    if imagem.getpixel((x, topo))[:3] == verde)
                    return cls(largura, altura, topo - 57, direita - 1280, baixo - 728, esquerda - 7)
            return cls(largura, altura)
        return cls()

    def direita(self, x):
        return x + (self.largura - 1301 if self.deslocamento_direita is None else self.deslocamento_direita)

    def esquerda(self, x):
        return x + self.deslocamento_esquerda

    def topo(self, y):
        return y + self.deslocamento_topo

    def baixo(self, y):
        return y + (self.altura - 769 if self.deslocamento_baixo is None else self.deslocamento_baixo)

    def caixa(self, caixa, *, horizontal='esquerda', vertical='topo'):
        x1, y1, x2, y2 = caixa
        if horizontal == 'direita':
            x1 = self.direita(x1)
        else:
            x1 = self.esquerda(x1)
        if horizontal in ('direita', 'estender'):
            x2 = self.direita(x2)
        else:
            x2 = self.esquerda(x2)
        if vertical == 'baixo':
            y1 = self.baixo(y1)
        elif vertical != 'real' and y1 >= 60:
            y1 = self.topo(y1)
        if vertical in ('baixo', 'estender'):
            y2 = self.baixo(y2)
        elif vertical != 'real' and y2 >= 60:
            y2 = self.topo(y2)
        return max(0, x1), max(0, y1), min(self.largura, x2), min(self.altura, y2)

    @property
    def grade(self):
        return self.caixa((0, 200, 1301, 548), horizontal='estender', vertical='estender')

    @property
    def linhas_grade(self):
        return range(self.topo(240), self.baixo(548) - 1, 21)

    @property
    def rodape_f2(self):
        return self.caixa((960, 604, 1275, 655), horizontal='direita', vertical='baixo')

    @property
    def observacoes_compra(self):
        return self.caixa((385, 638, 1280, 723), horizontal='direita', vertical='baixo')
