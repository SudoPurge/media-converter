"""Image conversion via Pillow."""

import os

try:
    from PIL import Image
    PIL_OK = True
except Exception:
    PIL_OK = False

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".ico"}


def probe(path):
    if not PIL_OK or not os.path.exists(path):
        return None
    try:
        with Image.open(path) as im:
            return {
                "width": im.width,
                "height": im.height,
                "format": im.format,
                "mode": im.mode,
                "frames": getattr(im, "n_frames", 1),
            }
    except Exception:
        return None


def convert_image(input_path, output_path, fmt, quality=85, resize=1.0,
                  remove_metadata=False, optimize=True, progressive=False):
    """Convert a single image. Returns (success, error_str)."""
    if not PIL_OK:
        return False, "Pillow not installed"
    try:
        with Image.open(input_path) as im:
            # Preserve animation for GIF
            if fmt == "gif" and getattr(im, "n_frames", 1) > 1:
                frames = []
                durations = []
                try:
                    for i in range(im.n_frames):
                        im.seek(i)
                        frames.append(im.copy())
                        durations.append(im.info.get("duration", 100))
                except EOFError:
                    pass
                # save animated gif
                if frames:
                    frames[0].save(
                        output_path, save_all=True, append_images=frames[1:],
                        duration=durations, loop=im.info.get("loop", 0),
                        optimize=optimize,
                    )
                    return True, ""
            # resize
            if resize and resize != 1.0:
                new_w = max(1, int(im.width * resize))
                new_h = max(1, int(im.height * resize))
                im = im.resize((new_w, new_h), Image.LANCZOS)
            # mode conversions for formats that need it
            if fmt in ("jpg", "jpeg") and im.mode in ("RGBA", "P", "LA"):
                # composite alpha onto white
                bg = Image.new("RGB", im.size, (255, 255, 255))
                if im.mode == "P":
                    im = im.convert("RGBA")
                if im.mode in ("RGBA", "LA"):
                    bg.paste(im, mask=im.split()[-1])
                    im = bg
                else:
                    im = im.convert("RGB")
            elif fmt == "bmp" and im.mode not in ("RGB", "L", "P", "1"):
                im = im.convert("RGB")
            elif fmt == "webp":
                pass

            save_kwargs = {}
            if fmt in ("jpg", "jpeg"):
                save_kwargs["quality"] = int(quality)
                save_kwargs["optimize"] = bool(optimize)
                if progressive:
                    save_kwargs["progressive"] = True
            elif fmt == "webp":
                save_kwargs["quality"] = int(quality)
                save_kwargs["method"] = 6
            elif fmt == "png":
                # quality interpreted as compression level 0-9 (invert-ish)
                lvl = max(0, min(9, int((100 - quality) / 11)))
                save_kwargs["compress_level"] = lvl
                save_kwargs["optimize"] = bool(optimize)
            elif fmt == "tiff":
                if optimize:
                    save_kwargs["compression"] = "tiff_lzw"
            elif fmt == "gif":
                save_kwargs["optimize"] = bool(optimize)

            if remove_metadata:
                # drop info dict
                im.info = {}

            fmt_map = {"jpg": "JPEG", "jpeg": "JPEG", "tif": "TIFF"}
            pil_fmt = fmt_map.get(fmt, fmt.upper())
            im.save(output_path, format=pil_fmt, **save_kwargs)
            return True, ""
    except Exception as e:
        return False, str(e)
