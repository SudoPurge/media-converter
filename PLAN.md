# Plano — Media Converter (conversor de mídia local)

> Status: **Fase 1 (fundação) implementada** — config, i18n, formats, ffmpeg (probe/detecção), images, converter (fila/threads), GUI básica + modo avançado. Fases 2-5 em andamento/polimento.
> Projeto irmão de `audio-transcriber` (mesmo padrão: Python + Tkinter/ttk, tema clam, i18n, config em `data/`).

---

## 1. Visão geral

Aplicativo desktop 100% local para converter **imagens, vídeos e áudios** entre
múltiplos formatos/codecs, com níveis de qualidade pré-definidos e um **modo
avançado** com controles granulares (resolução, bitrate, FPS, sample rate,
canais, CRF, preset, etc.).

- **Plataforma:** Windows / macOS / Linux (desktop).
- **Processamento:** 100% local, sem nuvem, sem API.
- **UI:** Tkinter + ttk (tema `clam`), consistente com `audio-transcriber`.
- **Motor:** `ffmpeg`/`ffprobe` (já instalado no PATH) para vídeo/áudio;
  `Pillow` para imagens (melhor controle de qualidade/compressão).
- **Conversão em lote:** fila de arquivos com progresso individual e global.

## 2. Objetivos e não-objetivos

**Objetivos**
- Converter arquivo único ou lote de arquivos mistos (imagem/vídeo/áudio).
- Escolher formato de saída + codec + qualidade (preset) de forma simples.
- Modo avançado para usuários que querem controle total.
- Preservar metadados quando possível; opção de remover.
- Feedback claro: progresso, log, erros por arquivo, cancelamento.
- Configurações persistidas (`data/config.json`).

**Não-objetivos (v1)**
- Edição não-destrutiva / timeline / cortes complexos (apenas trim simples opcional).
- Streaming / upload para nuvem.
- Conversão de formatos proprietários não suportados pelo FFmpeg.
- Interface web.

## 3. Stack e dependências

```
# Core
Pillow>=10.0.0            # imagens
# FFmpeg/ffprobe: binário externo, detectado no PATH (sem binding Python)

# Opcional
# pillow-heif             # HEIC/HEIF (futuro)
# pillow-avif-plugin      # AVIF (futuro)
# tkinterdnd2             # drag-and-drop de arquivos (opcional)
```

FFmpeg é chamado via `subprocess` com parsing de progresso (`-progress pipe:1`).
Detectar na inicialização; se ausente, avisar e desabilitar vídeo/áudio
(mantendo apenas imagens via Pillow).

## 4. Arquitetura (módulos)

```
media-converter/
├── main.py                 # entry point (config early, then gui)
├── requirements.txt
├── PLAN.md
├── README.md
├── app/
│   ├── __init__.py
│   ├── config.py           # paths, settings, presets, load/save
│   ├── i18n.py             # pt/en/es (reuso do padrão)
│   ├── formats.py          # catálogo de formatos/codecs/qualidades
│   ├── ffmpeg.py           # detecção, probe, comando, progresso
│   ├── images.py           # conversão via Pillow
│   ├── converter.py        # fila, worker threads, cancelamento
│   ├── utils.py            # helpers (tamanho, duração, etc.)
│   └── gui.py              # Tkinter UI
└── data/                   # runtime (config, logs)
```

Responsabilidades:
- `formats.py`: fonte única de verdade para formatos suportados, codecs,
  extensões, e mapeamento "preset de qualidade → parâmetros".
- `ffmpeg.py`: não sabe de UI; retorna comandos e emite progresso via callback.
- `converter.py`: orquestra fila, threads, cancelamento, agregação de resultados.
- `gui.py`: apenas UI; chama converter em thread; atualiza via `after()`.

## 5. Formatos e codecs suportados

### 5.1 Imagens (Pillow)
| Formato | Extensão | Qualidade | Observações |
|---|---|---|---|
| PNG | .png | compressão 0-9 | lossless |
| JPEG | .jpg/.jpeg | 1-100 | qualidade + subsampling |
| WebP | .webp | 1-100 | lossy/lossless |
| BMP | .bmp | — | sem compressão |
| TIFF | .tiff | — | compressão opcional |
| GIF | .gif | — | animado preservado (frames) |

### 5.2 Vídeo (FFmpeg)
| Container | Ext | Codecs de vídeo | Codecs de áudio |
|---|---|---|---|
| MP4 | .mp4 | H.264 (libx264), H.265 (libx265), AV1 (libaom-av1/svt-av1), MPEG-4 | AAC, MP3 |
| MKV | .mkv | H.264, H.265, VP9, AV1, MPEG-4 | AAC, Opus, Vorbis, FLAC, MP3 |
| WebM | .webm | VP8, VP9, AV1 | Opus, Vorbis |
| MOV | .mov | H.264, H.265, ProRes | AAC |
| AVI | .avi | MPEG-4, Xvid (mpeg4), H.264 | MP3, PCM |
| GIF | .gif | (frames) | — |

### 5.3 Áudio (FFmpeg)
| Formato | Ext | Codecs | Bitrate típico |
|---|---|---|---|
| MP3 | .mp3 | libmp3lame | 128/192/256/320 kbps, VBR |
| AAC | .m4a/.aac | aac/libfdk_aac | 128/192/256 kbps |
| Opus | .opus | libopus | 64/96/128/192 kbps |
| Vorbis | .ogg | libvorbis | q0-q10 |
| FLAC | .flac | flac | lossless |
| WAV | .wav | pcm_s16le | lossless |
| ALAC | .m4a | alac | lossless |

Codecs disponíveis dependem do build do FFmpeg instalado → detectar via
`ffmpeg -encoders` no startup e filtrar a UI.

## 6. Níveis de qualidade (presets)

Quatro presets estilo `audio-transcriber` (Baixo/Médio/Alto/Muito Alto) + **Custom**.

| Nível | Vídeo | Áudio | Imagem |
|---|---|---|---|
| Minimo | CRF 28, preset fast, 720p, 30fps, áudio 96k | 96 kbps | JPEG q60, resize 75% |
| Recomendado | CRF 23, preset medium, 1080p, 30fps, áudio 128k | 128 kbps | JPEG q80, resize 100% |
| Superior | CRF 18, preset slow, 1080p, 60fps, áudio 192k | 192 kbps | JPEG q92, resize 100% |
| Original | CRF 15, preset veryslow, resolução original, fps original, áudio 256k+ | 256-320 kbps | JPEG q98/PNG lossless, resize 100% |
| Custom | usuário define tudo | usuário define | usuário define |

Presets são apenas atalhos; modo avançado sobrescreve qualquer campo.

## 7. Modo básico vs avançado

**Modo Básico (padrão)**
- Seletor de formato de saída (filtrado por tipo de mídia do arquivo).
- Seletor de qualidade (Baixo/Médio/Alto/Muito Alto).
- Botão "Converter".

**Modo Avançado (toggle)**
Painel com controles granulares, agrupados por categoria. Campos desabilitados
quando não aplicáveis ao formato/codec escolhido.

Vídeo:
- Codec de vídeo (dropdown filtrado)
- Container (dropdown)
- Resolução: original / 4K / 1080p / 720p / 480p / custom WxH
- FPS: original / 24 / 30 / 60 / custom
- Bitrate alvo (kbps) OU CRF (0-51) — radio
- Preset de velocidade (ultrafast…veryslow)
- Perfil (baseline/main/high) quando H.264
- Pixel format (yuv420p, yuv422p, yuv444p)
- Deinterlace (checkbox)
- Codec de áudio + bitrate + sample rate + canais
- Remover áudio (checkbox)
- Faststart (movflags +faststart) para MP4 web

Áudio:
- Codec
- Bitrate (CBR) ou VBR quality
- Sample rate (original/22050/44100/48000/96000)
- Canais (original/mono/stereo)
- Normalização de volume (checkbox + target LUFS)
- Fade in/out (segundos)

Imagem:
- Formato
- Qualidade (%)
- Resize (% ou WxH com aspect ratio lock)
- Remover metadados (checkbox)
- Otimizar (checkbox)
- Progressive JPEG (checkbox)

Global:
- Sobrescrever arquivo existente (checkbox) / sufixo `_converted`
- Pasta de saída (mesma do original / escolher)
- Threads de processamento (1..N)
- Manter estrutura de pastas em lote

## 8. Fluxo de conversão (pipeline)

```
1. Usuário adiciona arquivos → fila (media-converter detecta tipo por extensão + ffprobe).
2. Para cada item:
   a. Probe (duração, resolução, codecs, sample rate).
   b. Validar compatibilidade (codec de saída disponível).
   c. Montar comando (ffmpeg ou Pillow).
   d. Executar em thread; emitir progresso (tempo processado / duração).
   e. Verificar sucesso; registrar resultado/erro.
3. Atualizar UI: status por item (pendente/convertendo/ok/erro), progresso global.
4. Cancelamento: mata processo ffmpeg (terminate), marca item como cancelado.
```

Progresso de vídeo/áudio via `-progress pipe:1` (parse `out_time_us`). Para
imagens, progresso indeterminado (barra pulsante) ou por arquivo.

## 9. UI (layout)

Seguir padrão `audio-transcriber`: janela 1600x900, mín 1024x600, scroll
quando necessário, header + body (2 colunas) + status bar.

```
┌─ Header (título + subtítulo) ─────────────────────────────┐
│ Body:                                                      │
│ ┌─ Coluna esquerda (peso 1) ─┐ ┌─ Coluna direita (peso 3) ┐│
│ │ Fila de arquivos            │ │ Abas: Básico | Avançado  ││
│ │  [lista com status]         │ │                          ││
│ │  [Adicionar] [Remover]      │ │ Info do arquivo selecionado│
│ │  [Limpar]                   │ │ (duração, res, codec...) ││
│ │                             │ │                          ││
│ │ Config global:              │ │ Configuração de saída     ││
│ │  pasta saída, threads,      │ │ (formato, codec, qualidade│
│ │  sobrescrever               │ │  ou controles granulares) ││
│ └─────────────────────────────┘ └──────────────────────────┘│
│ ┌─ Rodapé: progresso global + log + [Converter]/[Cancelar] ┐│
└────────────────────────────────────────────────────────────┘
```

- Drag-and-drop (opcional via `tkinterdnd2`); fallback: botão "Adicionar arquivos".
- Modo avançado: toggle switch no topo da coluna direita; quando ativo, mostra
  painel granular; quando inativo, mostra seletor de preset.
- Log colapsável.

## 10. Persistência / config

`data/config.json`:
```json
{
  "app_language": "pt",
  "output_dir": "",
  "overwrite": false,
  "suffix": "_converted",
  "threads": 2,
  "keep_structure": false,
  "advanced_mode": false,
  "last_format": { "image": "jpg", "video": "mp4", "audio": "mp3" },
  "last_quality": "Médio",
  "advanced": { "...": "..." },
  "ffmpeg_path": ""
}
```
Seguir padrão de `config.py` do `audio-transcriber` (ensure_dirs, load, save).

## 11. i18n

Reusar estrutura de `i18n.py` (dicionários pt/en/es, função `t(key, lang)`).
Chaves novas para todas as labels/botões/mensagens/erros.

## 12. Tratamento de erros e logging

- Cada item da fila tem status: `pending`, `probing`, `converting`, `done`,
  `error`, `cancelled`.
- Erros capturados por item (stderr do ffmpeg truncado) e exibidos no log
  detalhado.
- Falha de um arquivo não interrompe o lote.
- Log em arquivo `data/converter.log` (rotativo, últimos N MB).
- Validação prévia: codec de saída disponível, espaço em disco suficiente
  (estimativa), arquivo de entrada legível.

## 13. Estrutura de pastas (final)

```
media-converter/
├── main.py
├── requirements.txt
├── README.md
├── PLAN.md
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── i18n.py
│   ├── formats.py
│   ├── ffmpeg.py
│   ├── images.py
│   ├── converter.py
│   ├── utils.py
│   └── gui.py
└── data/            # runtime
```

## 14. Roadmap por fases

- **Fase 0 — Planejamento** (este documento) ✅ rascunho.
- **Fase 1 — Fundação:** config, i18n, formats, detecção de ffmpeg, probe.
- **Fase 2 — Motor de conversão:** ffmpeg.py (comando + progresso), images.py,
  converter.py (fila + threads + cancelamento).
- **Fase 3 — UI básica:** janela, fila, modo básico, progresso, log.
- **Fase 4 — Modo avançado:** painel granular, validação de campos, presets.
- **Fase 5 — Polimento:** i18n completa, config persistente, testes manuais,
  empacotamento (PyInstaller opcional).
- **Fase 6 — Extras (opcional):** drag-and-drop, HEIC/AVIF, trim, metadados.

## 15. Decisões abertas / riscos

1. **Dependência do FFmpeg externo:** usuário precisa instalar. Mitigação:
   detectar e exibir instruções; opção futura de bundling.
2. **Codecs disponíveis variam por build:** filtrar UI por `ffmpeg -encoders`.
3. **Performance em lotes grandes:** limitar concorrência (padrão 2 threads)
   e oferecer ajuste.
4. **Cancelamento de processo:** usar `subprocess.Popen` + `terminate()`; no
   Windows, pode ser necessário `taskkill` para processos filhos.
5. **GIF animado:** Pillow trata frames; FFmpeg também. Decidir motor por caso.
6. **Metadados/EXIF de imagens:** Pillow pode preservar via `info`; oferecer
   toggle "remover metadados" (privacidade).

## 16. Próximos passos

- [ ] Revisar e aprovar este plano.
- [ ] Definir se Fase 1 começa agora ou se há ajustes.
- [ ] (Opcional) instalar `tkinterdnd2` para drag-and-drop.

---

**Perguntas para você antes de codar:**
1. Quer que eu comece a implementar a Fase 1 agora?
2. Prefere manter 4 presets de qualidade ou ajustar os valores (CRF/bitrate)?
3. Drag-and-drop é essencial na v1 ou pode ficar para Fase 6?
