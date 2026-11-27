# Media Converter

Ferramenta desktop **gratuita e 100% offline** para converter **imagens, vídeos e
áudios** entre vários formatos/codecs, com níveis de qualidade e modo avançado.

- Python 3.10+ + Tkinter (tema `clam`), i18n pt/en/es
- Motor: FFmpeg/ffprobe (binário externo) + Pillow (imagens)
- Conversão em lote com fila, progresso por arquivo, cancelamento e som ao concluir
- Aceleração por GPU (NVENC/AMF/QSV/VAAPI/Vulkan) quando disponível

## Recursos

- Modo fácil: formato, preset (Minimo / Recomendado / Superior / Original), codec, resolução/FPS (vídeo), pasta de saída, GPU, som ao concluir.
- Modo avançado: codec, container, resolução/FPS custom, CRF/CBR, bitrate, preset de velocidade, pixel format, perfil H.264, áudio (codec/bitrate/sample rate/canais), imagem (qualidade/resize/metadados).
- UI adaptativa: mostra apenas seções relevantes por tipo de arquivo (imagem/áudio/vídeo).
- Aviso ao converter para resolução/FPS maior que o original (upscale sem ganho).
- Detecção real de encoders GPU (evita oferecer AMF/QSV em máquinas NVIDIA, etc.).
- Normalização automática de bitrate (número puro vira `k`).
- Log do comando FFmpeg (`CMD:`) para depuração.

## Requisitos

- Python 3.10+
- FFmpeg instalado e no PATH (https://ffmpeg.org/download.html)
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `sudo apt install ffmpeg` (ou equivalente)

Sem FFmpeg, apenas a conversão de imagens funciona.

## Instalação (desenvolvimento)

```bash
cd media-converter
python -m pip install -r requirements.txt
python main.py
```

## Empacotamento (PyInstaller)

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name "MediaConverter" --add-data "app;app" main.py   # Windows
pyinstaller --noconfirm --windowed --name "MediaConverter" --add-data "app:app" main.py    # macOS/Linux
```

Saída em `dist/MediaConverter/`. Para builds automatizados (Windows/macOS/Linux), veja
`.github/workflows/build.yml` (dispara em tags `v*` ou manualmente).

## Estrutura

Ver `PLAN.md`.

## Licença

MIT — veja `LICENSE`.
