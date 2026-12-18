# Manual do usuário · JUCEPI 1.0.0

## Todos os perfis

1. Com a [instalação configurada](README.md), abra iniciar.bat e mantenha a janela aberta. Entre em [127.0.0.1:5006/login](http://127.0.0.1:5006/login) com seu usuário e senha. Se receber uma senha temporária, troque-a no primeiro acesso.
2. Em **Visão geral**, escolha o ano e, se desejar, o mês. Confira aberturas, baixas, saldo e estoque. Use **Limpar filtros** para voltar ao período inicial. Empresas mostra a movimentação mensal e Setores econômicos mostra a composição do estoque.
3. Em **Indicadores Empresariais**, refine por município e setor. Confira a referência e a cobertura antes de interpretar uma variação. Um traço indica valor indisponível. Se não houver dados, amplie o período ou limpe o filtro.
4. Em **Análise Visual**, defina ano, ano de comparação, mês, município e setor. Observe o período de cada série. Passe o ponteiro nos pontos, use a legenda, consulte a tabela, amplie e feche com Escape. Use PNG para um gráfico ou entre e saia do modo apresentação pelo controle da página.
5. Em **Mapa empresarial**, selecione o indicador e período. Procure o município pelo nome ou clique no território. Leia a legenda e abra a ficha. Municípios sem registros continuam no mapa.
6. Em **Ranking Empresarial**, defina o critério, ajuste os filtros e selecione uma cidade. Abra o **perfil municipal** pelo acesso disponível no ranking ou mapa. Confira período, evolução, setores e cobertura. Volte à lista para escolher outra cidade.
7. Em **Análise Comparativa**, escolha de dois a cinco municípios com dados, o indicador e os períodos. Por exemplo, compare Teresina e Floriano em janeiro a dezembro de 2026 com os mesmos meses de 2025. Leia as diferenças na tabela e confira os gráficos. Evite interpretar uma série incompleta como queda.
8. Para trocar sua senha, abra a conta no cabeçalho, informe a senha atual e confirme a nova. Use de 10 a 256 caracteres com pelo menos seis diferentes. Para encerrar, escolha **Sair**. Se a sessão expirar, entre novamente e confira os filtros antes de repetir uma operação.

O perfil **Consulta** dispõe das funções analíticas. Em telas pequenas, use o menu no topo e Escape para fechá-lo.

## Gestor e administrador

1. Em **Relatórios**, escolha executivo, municipal, ranking, setor, comparativo, mensal ou anual. Ajuste o período e o formato. Para o relatório municipal selecione uma cidade. Para várias, escolha comparativo ou use **Usar Análise Comparativa**.
2. Clique em **Pré-visualizar**, confira período, municípios e totais. Baixe PDF, Excel ou CSV. Após alterar filtros ou atualizar a base, gere outra prévia. Confira o histórico na própria página. Guarde o arquivo em local autorizado.
3. Em **Importação de Dados**, consulte o histórico e verifique a situação dos lotes. Apenas o administrador pode enviar dados.

## Administrador

1. Antes de importar, faça [backup](DOCUMENTACAO_TECNICA.md). Baixe o modelo e preserve os cabeçalhos. Preencha uma linha por município, setor, ano e mês, com estoque final, aberturas e baixas inteiros não negativos. Use CSV ou XLSX de até 2 MiB e 2.000 registros, sem fórmulas.
2. Selecione o arquivo e valide. Examine erros e duplicatas. Corrija na origem e reenvie se preciso. Cancele se houver dúvida. Confirme a prévia válida em até dez minutos. Confira o histórico e consulte o mesmo período em Indicadores. Em outra aba, recarregue a página.
3. Em **Administração**, informe os dados da pessoa, escolha o menor perfil necessário e crie a conta. Entregue a senha temporária por canal privado. Ela vale por 30 minutos e é de uso único.
4. Localize a conta por nome, usuário ou e-mail. Expanda para editar, desativar ou redefinir a senha de outra pessoa. A redefinição encerra as sessões da conta. Mantenha pelo menos um administrador ativo. Se perder acesso, procure outro administrador.
5. Revise os limites de sessão e a auditoria na administração. Os horários da auditoria são UTC. Nunca projete senhas, dados de usuários ou registros de acesso durante a apresentação.
