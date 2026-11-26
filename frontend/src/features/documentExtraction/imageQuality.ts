export type ImageQualityReport = {
  ok: boolean;
  isPdf?: boolean;
  width?: number;
  height?: number;
  sharpness?: number;
  brightness?: number;
  warnings: string[];
};

const MIN_RECOMMENDED_WIDTH = 1200;
const MIN_LAPLACIAN_VARIANCE = 65;
const MIN_BRIGHTNESS = 75;
const MAX_BRIGHTNESS = 245;

export function analyzeGrayscaleMetrics(
  gray: Uint8Array,
  width: number,
  height: number,
): { brightness: number; sharpness: number } {
  let sum = 0;
  for (let i = 0; i < gray.length; i++) sum += gray[i];
  const brightness = gray.length ? sum / gray.length : 0;

  let lapSum = 0;
  let lapSqSum = 0;
  let count = 0;
  for (let y = 1; y < height - 1; y++) {
    const row = y * width;
    for (let x = 1; x < width - 1; x++) {
      const idx = row + x;
      const lap =
        4 * gray[idx] -
        gray[idx - 1] -
        gray[idx + 1] -
        gray[idx - width] -
        gray[idx + width];
      lapSum += lap;
      lapSqSum += lap * lap;
      count++;
    }
  }
  const mean = count ? lapSum / count : 0;
  const sharpness = count ? Math.max(0, lapSqSum / count - mean * mean) : 0;
  return { brightness, sharpness };
}

export function buildQualityWarnings(metrics: {
  width: number;
  height: number;
  brightness: number;
  sharpness: number;
}): string[] {
  const warnings: string[] = [];
  if (Math.max(metrics.width, metrics.height) < MIN_RECOMMENDED_WIDTH) {
    warnings.push(
      `Low resolution (${metrics.width}×${metrics.height}px). Capture closer or scan at 200+ DPI for cleaner handwriting OCR.`,
    );
  }
  if (metrics.sharpness < MIN_LAPLACIAN_VARIANCE) {
    warnings.push('Image looks blurry or out of focus. Retaking a sharper photo is recommended.');
  }
  if (metrics.brightness < MIN_BRIGHTNESS) {
    warnings.push('Image appears dark or heavily shadowed. Better lighting will improve accuracy.');
  } else if (metrics.brightness > MAX_BRIGHTNESS) {
    warnings.push('Image appears washed out or overexposed. Avoid direct flash glare.');
  }
  return warnings;
}

export async function assessImageQuality(file: File): Promise<ImageQualityReport> {
  if (file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) {
    return { ok: true, isPdf: true, warnings: [] };
  }
  if (typeof document === 'undefined' || typeof URL === 'undefined') {
    return { ok: true, warnings: [] };
  }
  const objectUrl = URL.createObjectURL(file);
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('Could not decode image preview'));
      img.src = objectUrl;
    });
    const width = image.naturalWidth;
    const height = image.naturalHeight;
    const scale = Math.min(1, 640 / Math.max(width, height, 1));
    const sw = Math.max(16, Math.round(width * scale));
    const sh = Math.max(16, Math.round(height * scale));
    const canvas = document.createElement('canvas');
    canvas.width = sw;
    canvas.height = sh;
    const ctx = canvas.getContext('2d');
    if (!ctx) return { ok: true, width, height, warnings: [] };
    ctx.drawImage(image, 0, 0, sw, sh);
    const { data } = ctx.getImageData(0, 0, sw, sh);
    const gray = new Uint8Array(sw * sh);
    for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
      gray[i] = Math.round(0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2]);
    }
    const { brightness, sharpness } = analyzeGrayscaleMetrics(gray, sw, sh);
    const warnings = buildQualityWarnings({ width, height, brightness, sharpness });
    return {
      ok: warnings.length === 0,
      width,
      height,
      brightness: Math.round(brightness),
      sharpness: Math.round(sharpness),
      warnings,
    };
  } catch {
    return { ok: true, warnings: [] };
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
