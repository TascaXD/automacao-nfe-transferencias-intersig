import unittest
from unittest.mock import patch, Mock
from datetime import date
from decimal import Decimal

from busca_automatica import buscar
from detalhes import ItemF4, LeituraF4, LeituraF8, LeituraCompra
from triagem import Movimento
from varredura import RegistroGrade, ResultadoVarredura
from triagem import selecionar
from solicitacoes import consolidar


class TestBusca(unittest.TestCase):
    def test_cinco_compras_apenas_uma_para_matriz(self):
        dia = date(2026,12,20)
        def movimento(codigo, transacao='357', tipo='E'):
            return Movimento(str(codigo),dia,'07',tipo,True,transacao,'9605', 'roxa' if tipo=='E' else 'verde')
        grade = [movimento(i) for i in range(10,15)] + [movimento(15,'400'),
                 movimento(16,'359','S'), movimento(17)]
        marco, triagem = selecionar(grade, lambda m:(m.codigo,'Cotação e valor'),
                           lambda m:(m.codigo,'986 1 SUSANA EXEMPLO' if m.codigo=='13' else 'LUCAS TESTE'))
        registros = tuple(RegistroGrade(i,m,str(200+i),v,s,'123',str(300+i),total_fatura=Decimal('1637.00') if m.codigo=='13' else None)
                          for i,(m,v,s) in enumerate(triagem))
        self.assertEqual(len(registros),5)
        motor=Mock()
        motor.executar.return_value=ResultadoVarredura(RegistroGrade(6,marco,'206'),registros,())
        app=Mock(parar=False)
        app.pedido.return_value=('Observações',object())
        def compra(imagem,numero,**kwargs):
            destino = 'MATRIZ' if numero=='303' else 'CORPORATIVO'
            observacao = (f'PEDIDO ORD-123-{numero} ENVIAR {destino}, REPOSIÇÃO','')
            if numero in ('300','301'):
                observacao = ('PEDIDO CLIENTE POR SC MESMO','OUTRA INDICAÇÃO')
            return LeituraCompra(numero,'07','123 / EMPRESA DE TESTE',
                       observacao,(),True)
        with patch('varredura.Varredura',return_value=motor), \
             patch('detalhes.ler_f8',return_value=LeituraF8((),(),True,0,'123')), \
             patch('detalhes.ler_f4',return_value=LeituraF4((ItemF4('203','1','00042',Decimal('50'),Decimal('32.74'),Decimal('1637.00')),),(),True,1,'123')), \
             patch('detalhes.ler_compra',side_effect=compra):
            resultado=buscar(app,'01/12/2026','21/12/2026')
        self.assertEqual(resultado.relatorio.count('| CORPORATIVO |'),2)
        self.assertEqual(resultado.relatorio.count('| SC |'),2)
        self.assertEqual(len(resultado.compras),1)
        self.assertEqual(resultado.compras[0].referencia,'13/1')
        self.assertEqual(consolidar(resultado.compras,[])[0].total,Decimal('50'))
        self.assertEqual(resultado.total_nfs_esperado,Decimal('1637.00'))
        self.assertNotIn('Resultado parcial',resultado.resumo)

    def test_leitura_em_ordem_e_quantidade_integral(self):
        dia = date(2026, 12, 20)
        registro = RegistroGrade(0, Movimento('101',dia,'07','E',True,'357',cor='roxa'),
                                 '202','SUSANA','CONSULTAR F8','Fornecedor A',total_fatura=Decimal('50.00'))
        marco = RegistroGrade(1, Movimento('102',dia,'07','S',True,'359','9605','verde'),'203')
        motor = Mock()
        motor.executar.return_value = ResultadoVarredura(marco,(registro,),())
        app = Mock(parar=False)
        app.pedido.return_value = ('Matriz',object())
        dados_f8 = LeituraF8(('123','124'),(),True,2,'Fornecedor A')
        dados_f4 = LeituraF4((ItemF4('202','1','0012',Decimal('3'),Decimal('10.00'),Decimal('30.00')),
                              ItemF4('202','2','0012',Decimal('2'),Decimal('10.00'),Decimal('20.00'))),(),True,2,'Fornecedor A')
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
        self.assertEqual(resultado.total_nfs_esperado,Decimal('50.00'))
        self.assertNotIn('Resultado parcial',resultado.resumo)

    def test_sem_marco_nao_abre_detalhes(self):
        registro = RegistroGrade(0, Movimento('101',date(2026,12,20),'07','E',True,'357',cor='roxa'),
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
        r=RegistroGrade(0,Movimento('101',dia,'07','E',True,'357',cor='roxa'),'202','SUSANA','CONSULTAR F8')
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

    def test_reaproveita_cache_passada_unica_sem_abrir_aba(self):
        dia = date(2026, 12, 20)
        registro = RegistroGrade(0, Movimento('101', dia, '07', 'E', True, '357', cor='roxa'),
                                 '202', 'SUSANA', 'CONSULTAR F8', 'Fornecedor A')
        marco = RegistroGrade(1, Movimento('102', dia, '07', 'S', True, '359', '9605', 'verde'), '203')
        motor = Mock()
        motor.executar.return_value = ResultadoVarredura(
            marco, (registro,), (), (),
            detalhes_f8=(('101', 'img_f8'),),
            detalhes_f4=(('101', 'img_f4'),),
        )
        app = Mock(parar=False)
        app.pedido.return_value = ('Matriz', object())
        with patch('varredura.Varredura', return_value=motor), \
             patch('detalhes.ler_f8', return_value=LeituraF8(('123',), (), True, 1, 'Fornecedor A')) as mf8, \
             patch('detalhes.ler_f4', return_value=LeituraF4((ItemF4('202', '1', '0012', Decimal('3')),), (), True, 1, 'Fornecedor A')) as mf4, \
             patch('detalhes.ler_compra', return_value=LeituraCompra('123', '07', 'Fornecedor A', ('Matriz', ''), (), True)):
            resultado = buscar(app, '01/12/2026', '21/12/2026')
        motor.abrir_aba.assert_not_called()
        mf8.assert_called_once_with('img_f8', '202')
        mf4.assert_called_once_with('img_f4', '202')
        self.assertEqual(len(resultado.compras), 1)


if __name__ == '__main__':
    unittest.main()
