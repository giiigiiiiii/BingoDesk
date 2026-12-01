# BingoSmart

Painel de bingo para feira: o operador chama manualmente os números de 1 a 75 e a tela da TV acompanha automaticamente.

## Requisitos

- Python 3.13 ou mais recente
- `pip` (instalado com o Python)

## Rodar nesta máquina

Abra o PowerShell na pasta `BingoSmart` e execute:

```powershell
.\.venv\Scripts\python.exe app.py
```

Depois, abra:

- Operador: `http://127.0.0.1:5000/`
- TV: `http://127.0.0.1:5000/tv`

Para exibir a TV em outra máquina da mesma rede, inicie o servidor com um endereço acessível na rede:

```powershell
.\.venv\Scripts\python.exe -m flask --app app run --host 0.0.0.0
```

Depois abra `http://IP-DO-COMPUTADOR:5000/tv`. Libere a porta 5000 no firewall somente para a rede confiável do evento.

## Rodar em outra máquina

O ambiente virtual (`.venv`) não é portátil: não o copie. Copie apenas o código do projeto e, no novo computador, execute:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Se a ativação de scripts estiver liberada, a alternativa é ` .\.venv\Scripts\Activate.ps1 ` e depois `python app.py`.

## Uso rápido

1. Digite um número inteiro de 1 a 75 no painel do operador e use **Adicionar**.
2. Números repetidos são recusados pelo servidor.
3. Use **Pausar Partida** para bloquear novas chamadas até retomar.
4. Use **Nova Partida** para encerrar a atual após confirmação.
5. Na TV, use **Tela Cheia** e ative o som com interação do usuário (exigência dos navegadores).

O banco local fica em `instance/bingo.db`. Faça uma cópia desse arquivo antes do evento se quiser preservar o estado atual.
