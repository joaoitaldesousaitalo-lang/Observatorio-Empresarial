# Hospedagem da demonstração em conta privada do responsável

O pacote Observatorio-nuvem.zip contém código e amostra fictícia. Use uma nova conta de administrador na nuvem. O banco hospedado é independente da instalação Windows. A página de login ficará acessível na internet. Não importe informações institucionais ou pessoais.

## Exemplo de instalação no PythonAnywhere

1. Crie uma aplicação Web com configuração manual e Python 3.13 em uma conta que ofereça essa versão. Confira o endereço exato atribuído à aplicação. Use um único worker. Ative Force HTTPS. Não mapeie a pasta do projeto, database ou a pasta privada como diretório estático.
2. Envie o ZIP pelo painel Files à pasta pessoal. Em um console Bash novo, para a primeira instalação, execute os comandos abaixo. A pasta observatorio deve estar vazia. A verificação do SQLite exige pelo menos 3.37.

```bash
mkdir ~/observatorio
cd ~/observatorio
unzip -n ~/Observatorio-nuvem.zip
python3.13 -m venv ~/.venvs/observatorio
source ~/.venvs/observatorio/bin/activate
python -c "import sqlite3; assert sqlite3.sqlite_version_info >= (3,37)"
python -m pip install -r requirements.txt
python nuvem.py preparar
python nuvem.py criar-admin
```

3. Digite a nova senha somente no prompt privado. A base e a chave serão mantidas em ~/.jucepi fora dos arquivos publicados. Faça backup protegido de ambos antes de trocar de ambiente. O comando preparar preserva uma base já criada.
4. Na página Web informe o caminho absoluto do ambiente virtual, por exemplo /home/USUARIO/.venvs/observatorio. No arquivo WSGI da aplicação nova, use o trecho abaixo, substituindo o domínio pelo nome atribuído ao site, sem https ou barras.

```python
from pathlib import Path
import sys
sys.path.insert(0, str(Path.home() / "observatorio"))
from nuvem import criar
application = criar("USUARIO.pythonanywhere.com")
```

5. Recarregue a aplicação. Acesse /login em HTTPS no notebook. Verifique o bloqueio de /api/dashboard em uma janela anônima, entre na conta, teste gráficos e relatório, saia e confira novamente após recarregar o serviço. Não use iniciar.bat no servidor.

A entrada WSGI pressupõe proxy confiável que defina o último IP encaminhado e o protocolo. Não exponha essa entrada diretamente em uma porta pública. As prévias ficam na memória de um processo. Para outro provedor, configure volume persistente e indique a mesma pasta em --pasta na preparação e no cadastro e como Path no segundo argumento de criar. Verifique as políticas de renovação e limites do provedor antes da publicação. A validação local não substitui o teste no domínio real.
