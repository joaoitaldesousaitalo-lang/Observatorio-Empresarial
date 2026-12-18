# Observatório Empresarial do Piauí — JUCEPI 1.0.0

Demonstração local para a Junta Comercial do Estado do Piauí. Reúne movimentação de empresas, indicadores, gráficos, mapa, ranking, perfis municipais, comparações, importações, relatórios e controle de acesso em um painel para gestores.

**Dados fictícios.** A amostra de 2025 e 2026 cobre 12 municípios e cinco setores. Os 224 limites municipais são geográficos. Não interprete a ausência de registros como zero ou os totais como estatísticas oficiais.

## Abrir uma instalação já configurada

Na pasta do projeto no VS Code, abra o terminal PowerShell e rode ` .\iniciar.bat`. Acesse [o login local](http://127.0.0.1:5006/login). Também é possível usar dois cliques no BAT. Use uma única instância. Encerre com Ctrl+C no terminal. Não repita a carga inicial ou o cadastro do administrador.

## Instalar em uma pasta nova no Windows

1. Extraia o ZIP em pasta gravável com acesso restrito. Prefira uma pasta sem sincronização. Abra a pasta que contém app.py. Use Python 3.11 ou posterior, SQLite 3.37 ou posterior incluído no Python e navegador atualizado. Para instalar pacotes, tenha acesso ao índice Python ou a um cache compatível.
2. Crie o ambiente e instale as dependências diretas nas versões indicadas.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Se preferir uv, execute `uv venv .venv` e `uv pip install --python .venv/Scripts/python.exe -r requirements.txt` em substituição aos dois comandos. Selecione o interpretador de .venv no VS Code.

3. Inicialize a amostra SQLite, aplique a migração de acesso e crie o primeiro administrador pelo terminal.

```powershell
.\.venv\Scripts\python.exe importar.py
.\.venv\Scripts\python.exe -m flask --app app migrar-acesso
.\.venv\Scripts\python.exe -m flask --app app criar-admin
```

Informe nome, usuário, e-mail e uma senha exclusiva pelo prompt oculto. Não há conta padrão no ZIP. Consulte [Acesso](ACESSO.md) antes de ajustar segredos, sessões ou perfis.

4. Confira a instalação e inicie.

```powershell
.\iniciar.bat --verificar
.\iniciar.bat
```

A verificação não inicia o servidor. Para executar pelo Python, use `.\.venv\Scripts\python.exe iniciar.py`. Se a porta estiver ocupada, verifique a instância aberta antes de iniciar outra. O iniciador não instala pacotes nem cria credenciais.

## Organização e referências

Flask e SQLite ficam nos módulos Python da raiz. HTML em templates, CSS, JavaScript, Chart.js, Leaflet e malha em static. A amostra vem de dados/empresas.json. O diretório database é criado localmente e contém informações sensíveis. Testes ficam em test_*.py e verificar_*.py.

- [Manual](MANUAL_USUARIO.md) e [roteiro para gestores](APRESENTACAO_PROJETO.md)
- [Arquitetura e recuperação](DOCUMENTACAO_TECNICA.md)
- [Testes e pendências](RELATORIO_TESTES.md) e [histórico](CHANGELOG.md)

Uso demonstrativo em loopback. Não exponha o servidor Flask à rede.


## Demonstração 1.0.0 no Render

A entrada de produção é a fábrica WSGI `render_demo:criar()`. A execução local continua com o procedimento anterior. Nunca exponha o servidor de desenvolvimento. Use apenas dados fictícios. O pacote antigo em entrega/ não inclui a configuração do Render.

### Preparar o GitHub

1. Use um repositório privado. Confira a amostra em dados/empresas.json e revise os arquivos antes do primeiro envio. O .gitignore não protege arquivos já rastreados nem identifica informações sigilosas pelo conteúdo.
2. Para a demonstração inclua os módulos Python da aplicação, render_demo.py, requirements.txt, render.yaml, .gitignore, README.md, templates/, static/ e somente a amostra validada em dados/. Inclua testes e documentação após revisão. Preserve os nomes e letras maiúsculas dos caminhos.
3. Confira `git status --short` e `git diff --cached --name-only`. Não envie database/, ambientes, credenciais, relatórios reais, backups ou arquivos de entrega. Teste com `python -m unittest discover` fora do ambiente do Render.

### Configurar o serviço após autorização

No painel do Render escolha **New → Blueprint**, conecte somente o repositório privado e selecione o render.yaml da raiz. A criação do Blueprint inicia a primeira implantação. Revise o plano Free antes de confirmar. Os próximos deploys são manuais. Use o domínio padrão HTTPS atribuído pelo Render.

| Variável | Configuração |
|---|---|
| PYTHON_VERSION | 3.13.12 no Blueprint. O SQLite precisa ser 3.37 ou posterior. |
| JUCEPI_AMBIENTE | render |
| JUCEPI_SECRET_KEY | O Blueprint gera 256 bits aleatórios. Em configuração manual gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"` e salve apenas no painel. |
| JUCEPI_DEMO_USUARIO | Informe no painel um identificador de 3 a 50 caracteres, começando com letra ou número. Use letras ASCII minúsculas, números, ponto, hífen ou sublinhado. |
| JUCEPI_DEMO_SENHA | Informe no painel uma senha exclusiva gerada por um gerenciador, de 16 a 256 caracteres com ao menos seis caracteres distintos. Não reutilize a chave de sessão. |
| PORT e RENDER_EXTERNAL_HOSTNAME | Fornecidos pelo Render. Não preencher manualmente. |

Comando de build

```sh
python -m pip install -r requirements.txt && python -m pip check
```

Comando de inicialização

```sh
gunicorn --bind 0.0.0.0:$PORT --workers 1 --timeout 120 'render_demo:criar()'
```

### Conta, isolamento e verificação

A cada início do worker, o sistema verifica o SHA-256 da amostra 1.0.0 e cria um SQLite temporário isolado com uma conta **GESTOR** e hash Argon2. Não execute criar-admin no Render. Para trocar o acesso, altere as variáveis no painel e reimplante. Compartilhe a senha apenas por canal privado. O acesso compartilhado não identifica individualmente os visitantes.

O servidor bloqueia administração, importações, histórico de importações e alteração de senha. Consultas, mapas e relatórios continuam disponíveis. Use um único worker atrás do proxy HTTPS do Render. O modo debug fica desativado. O banco local não é carregado. O bloqueio permanece até uma revisão explícita da configuração.

Após implantar, confirme que /login abre em HTTPS e /api/dashboard retorna 401 sem sessão. Entre, confira gráficos, mapa e relatórios, confirme 403 em /admin e /api/importacoes/historico e saia. Após reiniciar, valide o novo login sem duplicação da amostra.

O [plano gratuito](https://render.com/docs/free) suspende o serviço após 15 minutos sem tráfego e a retomada pode demorar. Há 750 horas mensais compartilhadas por workspace, limites de tráfego e de build e nenhum disco persistente gratuito. Sessões, auditoria e histórico de relatórios são temporários e recomeçam inclusive na troca de worker. Não use para produção institucional. Consulte também a [referência de Blueprints](https://render.com/docs/blueprint-spec).
