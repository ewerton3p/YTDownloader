# YT Downloader

Aplicativo desktop para Windows, feito em Python, para **pesquisar e baixar vídeos do YouTube** de um jeito simples: busque, escolha a qualidade e baixe vários vídeos ao mesmo tempo.

## Funcionalidades

- **Pesquisa de vídeos** com thumbnail, título, canal, duração, visualizações e data de publicação. Você também pode colar o link de um vídeo.
- **Rolagem infinita:** ao chegar no fim da lista, mais resultados são carregados automaticamente.
- **Títulos em português:** quando o autor traduziu o título, ele aparece em português, e o arquivo baixado leva esse nome.
- **Escolha de qualidade** por vídeo: Melhor qualidade, 1080p, 720p, 480p, 360p ou Somente áudio (M4A).
- **Downloads paralelos:** cada download roda em sua própria thread, com barra de progresso, velocidade e tempo restante. Você define de 1 a 5 downloads simultâneos, e os demais ficam na fila.
- **Cancelar, abrir o arquivo** baixado e **limpar** os concluídos.
- **Canais favoritos:** na barra abaixo da pesquisa, o botão **+** adiciona um canal pelo nome (`Manual do Mundo`), pelo @ (`@MrBeast`) ou pelo link. Clique no canal para ver os vídeos dele e use o **botão direito** para removê-lo.
- **Página Home:** mostra os vídeos mais recentes dos seus canais favoritos, do mais novo para o mais antigo. Sem favoritos, a Home fica vazia.
- **Preferências salvas:** pasta de destino, qualidade padrão e número de downloads simultâneos.

## Requisitos

- Windows 10 ou 11
- Python 3.10 ou superior (na instalação, marque "Add Python to PATH")
- Internet

O **ffmpeg**, usado para juntar áudio e vídeo nas qualidades acima de 720p, vem automaticamente com o pacote `imageio-ffmpeg`. Se você já tiver o ffmpeg no PATH, ele é usado.

## Instalação

```powershell
git clone https://github.com/ewerton3p/YTDownloader.git
cd YTDownloader
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Como executar

```powershell
.venv\Scripts\python main.py
```

Para abrir sem deixar uma janela de terminal aberta, use `.venv\Scripts\pythonw main.py`.

## Gerar o executável (.exe)

```powershell
.venv\Scripts\python -m pip install pyinstaller
.\build.bat
```

O executável é gerado em `dist\YTDownloader.exe`. É um arquivo único, que roda sem Python instalado e já inclui o ffmpeg.

> O Controle Inteligente de Aplicativos do Windows (Smart App Control) ou o Windows Defender podem bloquear executáveis novos sem assinatura digital. Se o SmartScreen avisar, clique em "Mais informações" e depois em "Executar assim mesmo".

## Onde ficam os dados

Tudo fica em `%APPDATA%\YTDownloader\`:

| Arquivo | Conteúdo |
|---|---|
| `settings.json` | pasta de destino, qualidade padrão, downloads simultâneos |
| `favoritos.json` | lista de canais favoritos (`channel_id`, `name`, `url`) |

Exemplo de `favoritos.json`:

```json
[
  {
    "channel_id": "UCKHhA5hN2UohhFDfNXB_cvQ",
    "name": "Manual do Mundo",
    "url": "https://www.youtube.com/channel/UCKHhA5hN2UohhFDfNXB_cvQ"
  }
]
```

## Estrutura do projeto

```
main.py                    ponto de entrada
build.bat                  gera o executável com PyInstaller
assets/icon.ico            ícone do aplicativo
ytdownloader/
  app.py                   interface (CustomTkinter)
  search.py                pesquisa no YouTube via yt-dlp
  channels.py              canais favoritos e vídeos dos canais (Home)
  downloader.py            fila e threads de download, qualidades, progresso
  pt_parsing.py            leitura de datas e visualizações em português
  settings.py              preferências do usuário
```

## Tecnologias

- [yt-dlp](https://github.com/yt-dlp/yt-dlp): busca e download
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter): interface
- [Pillow](https://python-pillow.org/): thumbnails
- [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg): ffmpeg embutido
- [PyInstaller](https://pyinstaller.org/): executável

## Dicas e problemas comuns

- **Downloads ou buscas começaram a falhar:** o YouTube muda com frequência. Atualize o yt-dlp com `pip install -U yt-dlp` e, se usar o executável, rode o `build.bat` de novo.
- **Qualidade menor que a escolhida:** o app baixa a melhor qualidade disponível até a que você escolheu. Vídeos antigos podem não ter 720p ou 1080p.
- **Data "há X dias":** a busca do YouTube informa apenas datas relativas. Ao colar o link de um vídeo, a data exata é mostrada.

## Aviso

Use este aplicativo apenas para baixar conteúdo que você tem o direito de baixar, respeitando os Termos de Serviço do YouTube e os direitos autorais.
