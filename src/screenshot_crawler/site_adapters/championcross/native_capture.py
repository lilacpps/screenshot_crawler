"""Verify a full-page source Canvas against Championcross's rendered Canvas."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from screenshot_crawler.core.capture import CaptureResult

NATIVE_CAPTURE_SCRIPT = r"""(() => {
  const prototype = CanvasRenderingContext2D.prototype;
  const drawImage = prototype.drawImage;
  const getImageData = prototype.getImageData;
  const getContext = HTMLCanvasElement.prototype.getContext;
  const toDataURL = HTMLCanvasElement.prototype.toDataURL;
  const records = new Map();
  let windowProof = null;

  function release() {
    windowProof = null;
    records.clear();
  }

  function arm(route, indices, byteLimit) {
    release();
    const roots = document.querySelectorAll('.-cv .-cv-pages');
    if (location.href !== route || roots.length !== 1 || !indices.length || indices.length > 2) return;
    const slots = new Set(indices.map(index => roots[0].children[index]));
    if (slots.size === indices.length && [...slots].every(slot => slot instanceof HTMLElement)) {
      windowProof = {route, slots, byteLimit};
    }
  }

  function snapshot(source, args) {
    const target = this.canvas;
    if (source === target || !(source instanceof HTMLCanvasElement) || args.length !== 8) return null;
    const [sx, sy, sw, sh, dx, dy, dw, dh] = args;
    if (!args.every(Number.isFinite) || sx || sy || dx || dy ||
        sw !== source.width || sh !== source.height || !sw || !sh ||
        sw * sh * 4 > windowProof.byteLimit || !target.width || !target.height ||
        target.width * target.height * 4 > windowProof.byteLimit ||
        dw < target.width || dw >= target.width + 1 ||
        dh < target.height || dh >= target.height + 1) return null;
    if (!this.getTransform().isIdentity || this.globalAlpha !== 1 ||
        this.globalCompositeOperation !== 'source-over' || this.filter !== 'none' ||
        this.shadowColor !== 'rgba(0, 0, 0, 0)' ||
        this.getContextAttributes().colorSpace !== 'srgb' ||
        getContext.call(source, '2d')?.getContextAttributes().colorSpace !== 'srgb') return null;

    // The source Canvas can be reused as soon as drawImage returns to the caller.
    const copy = document.createElement('canvas');
    copy.width = sw;
    copy.height = sh;
    const context = getContext.call(copy, '2d');
    drawImage.call(context, source, 0, 0);
    return {copy, context, args, targetWidth: target.width, targetHeight: target.height,
      smoothing: this.imageSmoothingEnabled, quality: this.imageSmoothingQuality};
  }

  function observedDraw(source, ...args) {
    const result = Reflect.apply(drawImage, this, [source, ...args]);
    if (!windowProof || location.href !== windowProof.route) return result;
    const target = this.canvas;
    try {
      const slot = target.closest('.-cv-page');
      if (!windowProof.slots.has(slot)) return result;
      const draws = (records.get(slot)?.draws || 0) + 1;
      // Keep at most one snapshot per armed slot, with bounded copies per turn.
      const record = {target, draws, candidate: null};
      records.set(slot, record);
      if (draws <= 4) record.candidate = snapshot.call(this, source, args);
    } catch (_) {
      release();
    }
    return result;
  }

  function reproduce(entry) {
    const {canvas, page, width, height} = entry;
    const record = records.get(page);
    const candidate = record?.candidate;
    if (!candidate || record.target !== canvas ||
        candidate.targetWidth !== width || candidate.targetHeight !== height) return null;
    const {copy, context, args, smoothing, quality} = candidate;
    const source = getImageData.call(context, 0, 0, copy.width, copy.height).data;
    // Opaque sRGB is the verified representation; other pixel formats use rendered capture.
    for (let i = 3; i < source.length; i += 4) if (source[i] !== 255) return null;

    const replay = document.createElement('canvas');
    replay.width = width;
    replay.height = height;
    const replayContext = getContext.call(replay, '2d');
    replayContext.imageSmoothingEnabled = smoothing;
    replayContext.imageSmoothingQuality = quality;
    drawImage.call(replayContext, copy, ...args);
    const replayed = new Uint32Array(getImageData.call(replayContext, 0, 0, width, height).data.buffer);
    const actual = new Uint32Array(getImageData.call(getContext.call(canvas, '2d'), 0, 0, width, height).data.buffer);
    for (let i = 0; i < actual.length; i++) if (actual[i] !== replayed[i]) return null;
    return copy;
  }

  function collect(entries, maxChars) {
    try {
      if (!windowProof || location.href !== windowProof.route ||
          prototype.drawImage !== observedDraw || entries.length !== windowProof.slots.size) return null;
      const sources = entries.map(reproduce);
      if (!sources.every(Boolean)) return null;
      const images = sources.map((source, i) => ({
        index: entries[i].index, width: source.width, height: source.height,
        dataUrl: toDataURL.call(source, 'image/png')
      }));
      return images.reduce((total, image) => total + image.dataUrl.length, 0) <= maxChars
        ? images : null;
    } catch (_) {
      // Browser-origin readback restrictions and unproven draws use the normal rendered path.
      return null;
    } finally {
      release();
    }
  }

  prototype.drawImage = observedDraw;
  window.__championcrossNativeCapture = Object.freeze({arm, collect});
})();"""


def encode_native_webp(
    source_pages: tuple[CaptureResult, ...], *, max_bytes: int
) -> tuple[CaptureResult, ...] | None:
    """Return an entire spread as lossless VP8L after exact RGBA round-trip."""

    output: list[CaptureResult] = []
    try:
        for source in source_pages:
            with Image.open(BytesIO(source.data)) as image:
                rgba = image.convert("RGBA")
            encoded = BytesIO()
            # Match the lossless WebP encoding effort used by Hanayume and Younganimal.
            rgba.save(encoded, format="WEBP", lossless=True, method=4)
            webp = encoded.getvalue()
            if webp[:4] != b"RIFF" or webp[8:16] != b"WEBPVP8L":
                return None
            with Image.open(BytesIO(webp)) as decoded:
                if decoded.size != rgba.size or decoded.convert("RGBA").tobytes() != rgba.tobytes():
                    return None
            output.append(CaptureResult(webp, rgba.width, rgba.height, "image/webp", ".webp"))
    except (OSError, ValueError, KeyError, Image.DecompressionBombError):
        return None
    return tuple(output) if sum(len(page.data) for page in output) <= max_bytes else None
