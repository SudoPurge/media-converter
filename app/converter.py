"""Conversion queue, worker threads, cancellation."""

import os
import re
import threading
import time
import uuid


def _normalize_bitrate(val):
    """Ensure bitrate values are interpreted as kbps-friendly by FFmpeg.

    Users often type '24000' meaning 24000 kbps. FFmpeg treats a bare number as
    bits/s, producing tiny files. Append 'k' when no unit suffix is present.
    """
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return s + "k"
    return s


def _positive_int(val):
    try:
        n = int(float(str(val).strip()))
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def _positive_float(val):
    try:
        n = float(str(val).strip())
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None

from . import ffmpeg, formats, images, config


class Job:
    def __init__(self, input_path):
        self.id = uuid.uuid4().hex[:8]
        self.input_path = input_path
        self.output_path = None
        self.media_type = None
        self.info = None
        self.status = "pending"  # pending/probing/converting/done/error/cancelled
        self.progress = 0
        self.error = ""

    def to_dict(self):
        return {
            "id": self.id,
            "input_path": self.input_path,
            "output_path": self.output_path,
            "media_type": self.media_type,
            "status": self.status,
            "progress": self.progress,
            "error": self.error,
        }


class Converter:
    def __init__(self):
        self.jobs = []
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._running = False
        self._workers = []
        self._reserved = set()
        # callbacks (set by caller)
        self.on_progress = None   # (job_id, percent, msg)
        self.on_item_done = None  # (job_id, success, error)
        self.on_finished = None   # ()
        self.on_log = None        # (msg)

    # ---------- queue management ----------
    def add_files(self, paths):
        added = []
        for p in paths:
            if not os.path.isfile(p):
                continue
            job = Job(p)
            job.media_type = _detect_type(p)
            with self._lock:
                self.jobs.append(job)
            added.append(job)
        return added

    def remove(self, job_id):
        with self._lock:
            self.jobs = [j for j in self.jobs if j.id != job_id]

    def clear(self):
        with self._lock:
            self.jobs = [j for j in self.jobs if j.status == "converting"]

    def get_jobs(self):
        with self._lock:
            return list(self.jobs)

    # ---------- control ----------
    def is_running(self):
        return self._running

    def cancel(self):
        self._cancel.set()

    def wait(self, timeout=None):
        workers = list(self._workers)
        deadline = (time.time() + timeout) if timeout else None
        for t in workers:
            remaining = None if deadline is None else max(0.0, deadline - time.time())
            try:
                t.join(remaining)
            except Exception:
                pass

    def start(self, settings, encoders):
        if self._running:
            return False
        self._cancel.clear()
        self._running = True
        with self._lock:
            self._reserved = set()
        threads_n = max(1, min(8, int(settings.get("threads", 2) or 2)))
        # reset pending
        for j in self.jobs:
            if j.status in ("pending", "error", "cancelled"):
                j.status = "pending"
                j.progress = 0
                j.error = ""
        self._workers = []
        for _ in range(threads_n):
            t = threading.Thread(target=self._worker_loop, args=(settings, encoders), daemon=True)
            self._workers.append(t)
            t.start()
        # monitor completion
        mon = threading.Thread(target=self._monitor, daemon=True)
        mon.start()
        return True

    def _monitor(self):
        for t in self._workers:
            t.join()
        # mark any remaining pending jobs as cancelled after a cancel request
        if self._cancel.is_set():
            with self._lock:
                leftovers = [j for j in self.jobs if j.status in ("pending", "probing")]
            for j in leftovers:
                j.status = "cancelled"
                j.error = "cancelled"
                self._emit_done(j, False, "cancelled")
        self._running = False
        if self.on_finished:
            try:
                self.on_finished()
            except Exception:
                pass

    def _worker_loop(self, settings, encoders):
        while True:
            if self._cancel.is_set():
                break
            job = self._next_pending()
            if job is None:
                break
            try:
                self._process_job(job, settings, encoders)
            except Exception as exc:
                job.status = "error"
                job.error = str(exc) or "erro inesperado"
                self._emit_done(job, False, job.error)

    def _next_pending(self):
        with self._lock:
            for j in self.jobs:
                if j.status == "pending":
                    j.status = "converting"
                    return j
        return None

    # ---------- processing ----------
    def _process_job(self, job, settings, encoders):
        # probe
        job.status = "probing"
        self._emit_progress(job, 0, "Analisando...")
        media_type = job.media_type or _detect_type(job.input_path)

        # probe info
        info = None
        if media_type in ("video", "audio"):
            info = ffmpeg.probe(settings.get("_ffprobe", ""), job.input_path)
            # A video container that actually only has audio (e.g. .mp4 with
            # just an audio stream) should be treated as audio.
            if media_type == "video" and info and not info.get("video") and info.get("audio"):
                media_type = "audio"
        elif media_type == "image":
            info = images.probe(job.input_path)
        job.media_type = media_type
        job.info = info
        duration = (info or {}).get("duration", 0.0) if isinstance(info, dict) else 0.0

        if media_type is None:
            job.status = "error"
            job.error = "Tipo de mídia não suportado"
            self._emit_done(job, False, job.error)
            return

        # determine output format (advanced container override wins)
        fmt_choice = _resolve_format(media_type, settings)
        if media_type == "video" and settings.get("advanced_mode"):
            adv = settings.get("advanced", {}) or {}
            if adv.get("video_container_override"):
                fmt_choice = adv["video_container_override"]
        fmt_choice = _valid_format(media_type, fmt_choice)

        # compute output path
        ext = _output_ext(media_type, fmt_choice, settings)
        out_root = settings.get("output_dir") or os.path.dirname(job.input_path)
        out_dir = out_root
        if settings.get("keep_structure") and settings.get("output_dir"):
            parent_name = os.path.basename(os.path.dirname(job.input_path)) or ""
            if parent_name:
                out_dir = os.path.join(out_root, parent_name)
        base = os.path.splitext(os.path.basename(job.input_path))[0]
        overwrite = bool(settings.get("overwrite"))
        suffix = "" if overwrite else (settings.get("suffix", "_converted") or "")
        out_path = os.path.join(out_dir, base + suffix + ext)
        # never overwrite the input file
        if os.path.abspath(out_path) == os.path.abspath(job.input_path):
            out_path = os.path.join(out_dir, base + "_converted" + ext)
        # reserve the path so two same-named jobs in parallel cannot collide
        out_path = self._reserve_path(out_path, overwrite)
        job.output_path = out_path
        try:
            os.makedirs(out_dir, exist_ok=True)
        except Exception:
            pass

        # check cancel
        if self._cancel.is_set():
            job.status = "cancelled"
            self._emit_done(job, False, "cancelled")
            return

        job.status = "converting"
        self._emit_progress(job, 1, "Convertendo...")

        if media_type == "image":
            ok, err = self._convert_image(job, settings, fmt_choice)
        elif media_type == "video":
            ok, err = self._convert_video(job, settings, fmt_choice, info, duration, encoders)
        elif media_type == "audio":
            ok, err = self._convert_audio(job, settings, fmt_choice, info, duration, encoders)
        else:
            ok, err = False, "Tipo de mídia não suportado"

        if self._cancel.is_set():
            job.status = "cancelled"
            self._emit_done(job, False, "cancelled")
            return

        if ok:
            job.status = "done"
            job.progress = 100
            self._emit_progress(job, 100, "Concluído")
            self._emit_done(job, True, "")
        else:
            job.status = "error"
            job.error = err or "erro desconhecido"
            self._emit_done(job, False, job.error)

    def _convert_image(self, job, settings, fmt_choice):
        adv = settings.get("advanced", {}) or {}
        quality = settings.get("image_quality")
        if quality is None:
            quality = (settings.get("quality_preset_values", {}) or {}).get("image", {}).get("quality", 85)
        try:
            quality = max(1, min(100, int(quality)))
        except (TypeError, ValueError):
            quality = 85
        resize = settings.get("image_resize", 1.0)
        try:
            resize = float(resize)
        except (TypeError, ValueError):
            resize = 1.0
        if resize <= 0:
            resize = 1.0
        remove_meta = settings.get("remove_metadata", False)
        optimize = settings.get("optimize", True)
        progressive = settings.get("progressive", False)
        if settings.get("advanced_mode"):
            quality = adv.get("image_quality", quality)
            try:
                quality = max(1, min(100, int(quality)))
            except (TypeError, ValueError):
                pass
            resize = adv.get("image_resize", resize)
            try:
                resize = float(resize)
            except (TypeError, ValueError):
                resize = 1.0
            if resize <= 0:
                resize = 1.0
            remove_meta = adv.get("remove_metadata", remove_meta)
            optimize = adv.get("optimize", optimize)
            progressive = adv.get("progressive", progressive)
        fmt = fmt_choice or "jpg"
        return images.convert_image(job.input_path, job.output_path, fmt, quality, resize, remove_meta, optimize, progressive)

    def _convert_video(self, job, settings, container, info, duration, encoders):
        ffmpeg_path = settings.get("_ffmpeg", "")
        ffprobe_path = settings.get("_ffprobe", "")
        adv_mode = settings.get("advanced_mode", False)
        preset_name = settings.get("quality", "Recomendado")
        preset = config.QUALITY_PRESETS.get(preset_name, config.QUALITY_PRESETS["Recomendado"])["video"]

        # allow advanced container override
        if adv_mode:
            _adv_tmp = settings.get("advanced", {}) or {}
            if _adv_tmp.get("video_container_override"):
                container = _adv_tmp["video_container_override"]

        # resolve params
        if adv_mode:
            adv = settings.get("advanced", {}) or {}
            vcodec = adv.get("video_codec") or None
            crf = adv.get("crf", None)
            if crf in (None, ""):
                crf = 23
            try:
                crf = int(crf)
            except (TypeError, ValueError):
                crf = 23
            vbitrate = _normalize_bitrate(adv.get("video_bitrate", None))
            bm = str(adv.get("bitrate_mode", "")).lower()
            use_bitrate = ("bitrate" in bm) or bool(adv.get("use_bitrate", False))
            if use_bitrate and not vbitrate:
                use_bitrate = False
            scale = adv.get("scale", "original") or "original"
            fps = adv.get("fps", "original") or "original"
            speed = adv.get("preset", "medium") or "medium"
            profile = adv.get("profile", None) or None
            pix_fmt = adv.get("pix_fmt", "yuv420p") or "yuv420p"
            deinterlace = adv.get("deinterlace", False)
            acodec = adv.get("audio_codec")
            abitrate = _normalize_bitrate(adv.get("audio_bitrate", "128k")) or "128k"
            sample_rate = adv.get("sample_rate", "original")
            channels = adv.get("channels", "original")
            remove_audio = adv.get("remove_audio", False)
            faststart = adv.get("faststart", True)
        else:
            vcodec = settings.get("video_codec")  # allow basic-mode codec choice
            crf = preset.get("crf", 23)
            vbitrate = preset.get("vbitrate")
            use_bitrate = vbitrate is not None
            scale = settings.get("scale", preset.get("scale", "original"))
            fps = settings.get("fps", preset.get("fps", "original"))
            speed = preset.get("preset", "medium")
            profile = None
            pix_fmt = "yuv420p"
            deinterlace = False
            acodec = settings.get("audio_codec")
            abitrate = _normalize_bitrate(preset.get("abitrate", "128k")) or "128k"
            sample_rate = "original"
            channels = "original"
            remove_audio = False
            faststart = True

        # validate codecs against the container (protects against stale config)
        allowed_v = formats.container_video_codecs(container, encoders)
        if not allowed_v:
            allowed_v = formats.VIDEO_CONTAINERS.get(container, {}).get("video_codecs", [])
        if vcodec not in allowed_v:
            vcodec = allowed_v[0] if allowed_v else None
        if not vcodec:
            return False, "Nenhum codec de vídeo disponível para este container"
        allowed_a = formats.container_audio_codecs(container, encoders)
        if not allowed_a:
            allowed_a = formats.VIDEO_CONTAINERS.get(container, {}).get("audio_codecs", [])
        if acodec and allowed_a and acodec not in allowed_a:
            acodec = allowed_a[0]
        if not acodec:
            acodec = allowed_a[0] if allowed_a else None

        container_info = formats.VIDEO_CONTAINERS.get(container, {})

        full = ["-i", job.input_path]

        # video filters
        vf = []
        if deinterlace:
            vf.append("yadif")
        # scale
        if scale and scale != "original" and scale != "custom":
            # scale to height preserving aspect
            vf.append(f"scale=-2:{scale}")
        elif scale == "custom":
            cw = _positive_int(adv.get("custom_width")) if adv_mode else None
            ch = _positive_int(adv.get("custom_height")) if adv_mode else None
            if cw and ch:
                vf.append(f"scale={cw}:{ch}")
            elif cw:
                vf.append(f"scale={cw}:-2")
            elif ch:
                vf.append(f"scale=-2:{ch}")
        if fps and fps != "original" and fps != "custom":
            vf.append(f"fps={fps}")
        elif fps == "custom" and adv_mode:
            cfps = _positive_float(adv.get("custom_fps"))
            if cfps:
                vf.append(f"fps={cfps:g}")
        if vf:
            full += ["-vf", ",".join(vf)]

        # video codec
        full += ["-c:v", vcodec]
        if vcodec in ("libx264", "libx265"):
            if use_bitrate and vbitrate:
                full += ["-b:v", vbitrate]
            elif crf is not None:
                full += ["-crf", str(crf)]
            full += ["-preset", speed]
            if profile and (("264" in str(vcodec)) or ("h264" in str(vcodec))):
                full += ["-profile:v", profile]
            full += ["-pix_fmt", pix_fmt]
        elif vcodec in ("libvpx", "libvpx-vp9"):
            if use_bitrate and vbitrate:
                full += ["-b:v", vbitrate]
            elif crf is not None:
                full += ["-crf", str(crf), "-b:v", "0"]
            full += ["-cpu-used", "4" if speed in ("fast", "faster") else "2"]
        elif vcodec == "libaom-av1":
            if use_bitrate and vbitrate:
                full += ["-b:v", vbitrate]
            elif crf is not None:
                full += ["-crf", str(crf)]
            full += ["-cpu-used", "4"]
        elif any(k in vcodec for k in ("nvenc", "amf", "qsv", "vaapi", "vulkan")):
            # GPU / hardware encoders
            if use_bitrate and vbitrate:
                full += ["-b:v", vbitrate]
            elif crf is not None:
                if "nvenc" in vcodec:
                    full += ["-cq", str(crf)]
                elif "qsv" in vcodec:
                    full += ["-global_quality", str(crf)]
                elif "amf" in vcodec:
                    full += ["-rc", "cqp", "-qp_i", str(crf),
                             "-qp_p", str(crf), "-qp_b", str(crf)]
                else:
                    full += ["-qp", str(crf)]
            # preset mapping for nvenc
            if "nvenc" in vcodec:
                pmap = {"ultrafast": "p1", "superfast": "p1", "veryfast": "p2",
                        "faster": "p3", "fast": "p4", "medium": "p4",
                        "slow": "p5", "slower": "p6", "veryslow": "p7"}
                full += ["-preset", pmap.get(speed, "p4")]
            elif "amf" in vcodec:
                amap = {"ultrafast": "0", "superfast": "0", "veryfast": "0",
                        "faster": "1", "fast": "1", "medium": "1",
                        "slow": "2", "slower": "2", "veryslow": "2"}
                full += ["-quality", amap.get(speed, "1")]
            if profile and "264" in str(vcodec):
                full += ["-profile:v", profile]
            full += ["-pix_fmt", pix_fmt]
        elif vcodec == "mpeg4":
            if use_bitrate and vbitrate:
                full += ["-b:v", vbitrate]
            else:
                q = max(2, min(31, int(round((crf or 23) / 2))))
                full += ["-q:v", str(q)]
        else:
            if vbitrate:
                full += ["-b:v", vbitrate]

        # audio
        if remove_audio or not acodec or container == "gif":
            full += ["-an"]
        else:
            full += ["-c:a", acodec]
            full += ["-b:a", abitrate]
            if sample_rate and sample_rate != "original":
                full += ["-ar", str(sample_rate)]
            if channels == "mono":
                full += ["-ac", "1"]
            elif channels == "stereo":
                full += ["-ac", "2"]

        # faststart
        if faststart and container_info.get("supports_faststart"):
            full += ["-movflags", "+faststart"]

        full += [job.output_path]

        if self.on_log:
            try:
                self.on_log("CMD: " + " ".join(full))
            except Exception:
                pass

        # run
        cancel_check = lambda: self._cancel.is_set()
        def prog(pct, _):
            if pct is not None and pct >= 0:
                job.progress = pct
                self._emit_progress(job, pct, None)
        ok, err = ffmpeg.run_ffmpeg(ffmpeg_path, full, duration=duration, progress_cb=prog, cancel_check=cancel_check)
        # clean stderr
        if not ok and err:
            err = err.strip().splitlines()[-5:]
            err = "\n".join(err)
        return ok, err

    def _convert_audio(self, job, settings, fmt, info, duration, encoders):
        ffmpeg_path = settings.get("_ffmpeg", "")
        adv_mode = settings.get("advanced_mode", False)
        preset_name = settings.get("quality", "Recomendado")
        preset = config.QUALITY_PRESETS.get(preset_name, config.QUALITY_PRESETS["Recomendado"])["audio"]

        if adv_mode:
            adv = settings.get("advanced", {}) or {}
            codec = adv.get("audio_codec") or None
            bitrate = _normalize_bitrate(adv.get("audio_bitrate", preset.get("bitrate", "128k")))
            if bitrate in (None, ""):
                bitrate = _normalize_bitrate(preset.get("bitrate", "128k")) or "128k"
            sample_rate = adv.get("sample_rate", "original") or "original"
            channels = adv.get("channels", "original") or "original"
            normalize = adv.get("normalize", False)
            fadein = _positive_float(adv.get("fadein", 0)) or 0.0
            fadeout = _positive_float(adv.get("fadeout", 0)) or 0.0
            vbr = adv.get("vbr", False)
        else:
            codec = settings.get("audio_codec")
            bitrate = _normalize_bitrate(preset.get("bitrate", "128k")) or "128k"
            sample_rate = "original"
            channels = "original"
            normalize = False
            fadein = 0.0
            fadeout = 0.0
            vbr = False

        allowed = formats.audio_format_codecs(fmt, encoders)
        if not allowed:
            allowed = formats.AUDIO_FORMATS.get(fmt, {}).get("codecs", [])
        if codec not in allowed:
            codec = allowed[0] if allowed else None
        if not codec:
            return False, "Nenhum codec de áudio disponível para este formato"

        full = ["-i", job.input_path]
        af = []
        if normalize:
            af.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        if fadein > 0:
            af.append(f"afade=t=in:ss=0:d={fadein:g}")
        if fadeout > 0 and duration:
            start = max(0, duration - fadeout)
            af.append(f"afade=t=out:st={start:g}:d={fadeout:g}")
        if af:
            full += ["-af", ",".join(af)]

        full += ["-c:a", codec]
        lossless = codec in ("flac", "alac") or str(codec).startswith("pcm_")
        # bitrate vs vbr
        if codec == "libmp3lame" and vbr:
            full += ["-q:a", "2"]
        elif not lossless and bitrate:
            full += ["-b:a", bitrate]
        if sample_rate and sample_rate != "original":
            full += ["-ar", str(sample_rate)]
        if channels == "mono":
            full += ["-ac", "1"]
        elif channels == "stereo":
            full += ["-ac", "2"]

        full += [job.output_path]

        if self.on_log:
            try:
                self.on_log("CMD: " + " ".join(full))
            except Exception:
                pass

        cancel_check = lambda: self._cancel.is_set()
        def prog(pct, _):
            if pct is not None and pct >= 0:
                job.progress = pct
                self._emit_progress(job, pct, None)
        ok, err = ffmpeg.run_ffmpeg(ffmpeg_path, full, duration=duration, progress_cb=prog, cancel_check=cancel_check)
        if not ok and err:
            err = "\n".join(err.strip().splitlines()[-5:])
        return ok, err

    # ---------- helpers ----------
    def _reserve_path(self, path, overwrite):
        with self._lock:
            norm = os.path.normcase(os.path.abspath(path))
            if overwrite and norm not in self._reserved:
                chosen = path
            else:
                chosen = _unique_path(path, self._reserved)
            self._reserved.add(os.path.normcase(os.path.abspath(chosen)))
            return chosen

    def _emit_progress(self, job, pct, msg):
        if self.on_progress:
            try:
                self.on_progress(job.id, pct, msg)
            except Exception:
                pass
        return False

    def _emit_done(self, job, success, error):
        if self.on_item_done:
            try:
                self.on_item_done(job.id, success, error)
            except Exception:
                pass


def _unique_path(path, reserved=None):
    reserved = reserved or set()

    def taken(p):
        return (os.path.exists(p)
                or os.path.normcase(os.path.abspath(p)) in reserved)

    if not taken(path):
        return path
    root, ext = os.path.splitext(path)
    i = 1
    while taken(f"{root}_{i}{ext}"):
        i += 1
    return f"{root}_{i}{ext}"


def _valid_format(media_type, fmt):
    if media_type == "image":
        return fmt if fmt in formats.IMAGE_FORMAT_KEYS else "jpg"
    if media_type == "video":
        return fmt if fmt in formats.VIDEO_CONTAINER_KEYS else "mp4"
    if media_type == "audio":
        return fmt if fmt in formats.AUDIO_FORMAT_KEYS else "mp3"
    return fmt


def _detect_type(path):
    return ffmpeg.detect_type_by_ext(path)


def _resolve_format(media_type, settings):
    if media_type == "image":
        return settings.get("image_format") or settings.get("last_format", {}).get("image", "jpg")
    if media_type == "video":
        return settings.get("video_container") or settings.get("last_format", {}).get("video", "mp4")
    if media_type == "audio":
        return settings.get("audio_format") or settings.get("last_format", {}).get("audio", "mp3")
    return None


def _output_ext(media_type, fmt_choice, settings):
    if media_type == "image":
        return formats.image_ext_for_key(fmt_choice or "jpg")
    if media_type == "video":
        return formats.container_ext(fmt_choice or "mp4")
    if media_type == "audio":
        return formats.audio_ext(fmt_choice or "mp3")
    return ""
