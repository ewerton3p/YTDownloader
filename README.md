# YT Downloader

Aplicativo desktop em Python para pesquisar e baixar vídeos do YouTube.

- Pesquisa por texto (ou cole um link direto) com thumbnail, título, canal, duração e visualizações
- Escolha da qualidade por vídeo: Melhor qualidade, 1080p, 720p, 480p, 360p ou somente áudio (M4A)
- Vários downloads ao mesmo tempo, cada um em sua própria thread, com barra de progresso, velocidade e tempo restante
- Limite de downloads simultâneos ajustável (1 a 5); os excedentes ficam na fila
- Cancelar downloads, abrir o arquivo baixado e limpar a lista de concluídos
- Barra de canais favoritos: o botão "+" adiciona um canal pelo nome, @ ou link; clique no canal para ver os vídeos dele e clique com o botão direito para remover
- Página Home com os vídeos mais recentes dos canais favoritos (vazia se não houver favoritos)
- Canais favoritos salvos em `%APPDATA%\YTDownloader\favoritos.json`
- Pasta de destino, qualidade padrão e nº de downloads simultâneos ficam salvos entre execuções

## Requisitos

- Python 3.10 ou superior (no Windows, marque "Add Python to PATH" na instalação)
- Internet

O ffmpeg (necessário para juntar áudio e vídeo em qualidades acima de 720p) é instalado
automaticamente pelo pacote `imageio-ffmpeg`. Se você já tiver o ffmpeg no PATH, ele é usado.

## Como executar (Windows)

```powershell
cd C:\Users\ewert\source\repos\YTDownloader
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Estrutura

```
main.py                    ponto de entrada
ytdownloader/
  app.py                   interface (CustomTkinter)
  search.py                pesquisa no YouTube via yt-dlp
  downloader.py            fila e threads de download, qualidades, progresso
  channels.py              canais favoritos (JSON) e vídeos dos canais
  pt_parsing.py            leitura de datas/visualizações em português
  settings.py              preferências salvas em %APPDATA%\YTDownloader\settings.json
```

## Gerar executável

Com o `.venv` criado e as dependências instaladas, instale o PyInstaller e rode o `build.bat`:

```powershell
.venv\Scripts\python -m pip install pyinstaller
.\build.bat
```

O executável é gerado em `dist\YTDownloader.exe` (arquivo único, já com o ffmpeg embutido).
Ele pode ser copiado para qualquer pasta ou outro PC com Windows, sem precisar de Python.

## Dicas

- Se downloads começarem a falhar, atualize o yt-dlp: `pip install -U yt-dlp`
  (o YouTube muda com frequência e o yt-dlp acompanha essas mudanças).
  Depois, rode o `build.bat` de novo para atualizar o executável.

Use o aplicativo apenas para conteúdo que você tem direito de baixar.
