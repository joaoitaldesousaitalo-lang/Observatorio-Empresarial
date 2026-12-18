# Acesso local ao Observatório Empresarial do Piauí

Use o PowerShell na pasta do projeto. Em uma instalação com a base demonstrativa já inicializada, instale os pacotes e aplique a migração uma vez.

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app migrar-acesso
```

A migração verifica a cópia em `database/backups` antes de criar as tabelas. O banco de dados e os backups estão fora do Git. Restrinja o acesso à pasta do Windows e verifique o compartilhamento e a sincronização do OneDrive. Não disponibilize esses arquivos pela web.

## Primeiro administrador

Execute apenas no terminal local.

```powershell
.\.venv\Scripts\python.exe -m flask --app app criar-admin
```

Informe nome, usuário, e-mail, uma frase-senha única e a confirmação. O terminal oculta a digitação da senha. Use de 10 a 256 caracteres e pelo menos seis caracteres diferentes. Não passe a senha por argumentos, não a envie pelo chat e mantenha-a em um gerenciador de senhas. O comando recusa nova execução após o cadastro inicial.

## Iniciar o sistema

```powershell
.\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5006 --no-debugger --no-reload
```

Abra [a tela de login](http://127.0.0.1:5006/login). Execute uma única instância. No servidor iniciado no terminal, use Ctrl+C para encerrar. A sessão local expira após 30 minutos de inatividade ou 8 horas desde a autenticação por padrão. O administrador pode ajustar esses limites.

A aplicação lê `JUCEPI_SECRET_KEY` do ambiente. Na ausência dessa variável, gera 48 bytes aleatórios para o processo. Reiniciar o servidor nesse modo encerra as sessões anteriores. Não grave a chave no repositório. A configuração `JUCEPI_HTTPS=1` ou `JUCEPI_AMBIENTE` diferente de `local` exige conexão segura. O servidor de desenvolvimento deve ficar restrito ao computador local.

## Contas e auditoria

- **Administrador** pode criar e editar contas, configurar sessões, redefinir senhas de terceiros, importar dados e consultar as últimas 200 atividades. A auditoria usa UTC.
- **Gestor** consulta os módulos analíticos, o histórico de importação e gera relatórios.
- **Consulta** acessa os módulos analíticos.
- Todos podem alterar a própria senha em Minha Conta. A troca encerra as sessões da conta.
- Entregue a senha temporária ao titular por canal privado. O primeiro login consome a credencial e exige a troca imediata. Ela vale por 30 minutos. Se o titular fechar a sessão antes da troca, gere uma nova credencial.
- Desative contas antigas para preservar o histórico. Mantenha um segundo administrador com acesso confirmado para recuperação. Não há recuperação pública por e-mail.

## Verificação

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Os testes usam bancos descartáveis. As verificações opcionais `verificar_*.py` também precisam de Playwright com Edge. A verificação de documentos requer PyMuPDF e pypdf.
