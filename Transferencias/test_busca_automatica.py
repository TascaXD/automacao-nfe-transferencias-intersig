import unittest
from unittest.mock import patch, Mock
from datetime import date
from decimal import Decimal

from busca_automatica import buscar
from detalhes import ItemF4, LeituraF4, LeituraF8, LeituraCompra
from triagem import Movimento
from varredura import RegistroGrade, ResultadoVarredura


class TestBusca(unittest.TestCase):
    def test_leitura_em_ordem_e_quantidade_integral(self):
        dia = date(2026, 12, 20)
        registro = RegistroGrade(0, Movimento('101',dia,'07','E',True,cor='roxa'),
                                 '202','SUSANA','CONSULTAR F8','Fornecedor A')
        marco = RegistroGrade(1, Movimento('102',dia,'07','S',True,'359','9605','verde'),'203')
        motor = Mock()
        motor.executar.return_value = ResultadoVarredura(marco,(registro,),())
        app = Mock(parar=False)
        app.pedido.return_value = ('Matriz',object())
        dados_f8 = LeituraF8(('123','124'),(),True,2,'Fornecedor A')
        dados_f4 = LeituraF4((ItemF4('202','1','0012',Decimal('3')),
                              ItemF4('202','2','0012',Decimal('2'))),(),True,2,'Fornecedor A')
        def compra(imagem, numero, **kwargs):
            return LeituraCompra(numero,'07','Fornecedor A',('Matriz',''),(),True)
        with patch('varredura.Varredura',return_value=motor), \
             patch('detalhes.ler_f8',return_value=dados_f8), \
             patch('detalhes.ler_f4',return_value=dados_f4), \
             patch('detalhes.ler_compra',side_effect=compra):
            resultado = buscar(app,'01/12/2026','21/12/2026')
        self.assertEqual([c.args[1] for c in motor.abrir_aba.call_args_list],['F8','F4'])
        self.assertEqual([c.args[0] for c in app.pedido.call_args_list],['123','124'])
        self.assertEqual([i.recebido for i in resultado.compras], [Decimal('3'), Decimal('2')])
        self.assertEqual([i.referencia for i in resultado.candidatos],['101/1','101/2'])
        self.assertIn('SKU 0012: 5',resultado.relatorio)
        self.assertNotIn('Resultado parcial',resultado.resumo)

    def test_sem_marco_nao_abre_detalhes(self):
        registro = RegistroGrade(0, Movimento('101',date(2026,12,20),'07','E',True,cor='roxa'),
                                 '202','SUSANA','CONSULTAR F8')
        motor = Mock()
        motor.executar.return_value = ResultadoVarredura(None,(registro,),('Marco ausente',))
        app = Mock(parar=False)
        with patch('varredura.Varredura',return_value=motor):
            resultado = buscar(app,'01/12/2026','21/12/2026')
        motor.abrir_aba.assert_not_called()
        app.pedido.assert_not_called()
        self.assertEqual(resultado.compras,())
        self.assertIn('Marco de cotação não confirmado',resultado.relatorio)

    def test_sku_legivel_com_quantidade_ilegivel_fica_para_revisao(self):
        dia=date(2026,12,20)
        r=RegistroGrade(0,Movimento('101',dia,'07','E',True,cor='roxa'),'202','SUSANA','CONSULTAR F8')
        marco=RegistroGrade(1,Movimento('102',dia,'07','S',True,'359','9605','verde'),'203')
        motor=Mock()
        motor.executar.return_value=ResultadoVarredura(marco,(r,),())
        with patch('varredura.Varredura',return_value=motor), \
             patch('detalhes.ler_f8',return_value=LeituraF8((),('Sem pedidos legíveis.',),False)), \
             patch('detalhes.ler_f4',return_value=LeituraF4((ItemF4('202','1','0012',None),),('Quantidade ilegível.',),False)):
            resultado=buscar(Mock(parar=False),'01/12/2026','21/12/2026')
        self.assertFalse(resultado.compras)
        self.assertEqual(resultado.candidatos[0].sku,'0012')
        self.assertIsNone(resultado.candidatos[0].recebido)
        self.assertNotIn('SKU 0012: ',resultado.relatorio)


if __name__ == '__main__':
    unittest.main()
