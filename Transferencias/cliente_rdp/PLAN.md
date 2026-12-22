# Cliente RDP de teste

- Hospedar o ActiveX oficial do Windows e abrir apenas o programa Vendas publicado no perfil local existente.
- Ler o perfil em memória, preservar destino, gateway, broker e autenticação. Não salvar credenciais, alterar perfil, políticas ou servidor.
- Bloquear uma nova conexão enquanto o cliente RDP convencional estiver aberto e impedir duas instâncias do piloto.
- Usar o login interativo oficial e testar `SendKeys` em uma grade de consulta confirmada, com outro aplicativo em primeiro plano.
- Aceite local: compilação, configuração do perfil sem conexão, teste do bloqueio e encerramento. Aceite real: Vendas SC, uma conexão, movimento confirmado e foco externo preservado.

## Estado do piloto

- Abra `Abrir cliente RDP.cmd --offline` para validar a inicialização sem conexão. Para tentativa interativa, feche antes o Vendas convencional e execute o mesmo arquivo sem argumento.
- O piloto lê o perfil original `VENDAS.rdp` da Área de Trabalho, aplica as configurações de conexão sem alterar o arquivo e mantém os recursos locais redirecionados desativados para consulta. O login é apresentado pelo controle Windows.
- Compilação x64, configuração offline, bloqueio do cliente convencional e de uma segunda instância do piloto confirmados. Os 49 testes anteriores das transferências passaram.
- O gateway recusou a conexão após a senha com código RDP 50331656 (estendido 0); os mesmos parâmetros explícitos de credenciais do perfil foram reproduzidos e o erro persistiu. Cliente encerrado e acesso convencional reaberto, confirmado com uma janela Vendas visível.
- Se a conexão for homologada pela TI, abra uma grade SC, selecione uma linha e coloque outro programa em primeiro plano. `python -B Transferencias\cliente_rdp\testar_fundo.py` valida o avanço de uma linha e o foco, sem gravar registros.
