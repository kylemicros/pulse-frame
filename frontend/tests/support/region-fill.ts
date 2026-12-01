import type { Page } from '@playwright/test';
import type { PatchName } from './mock-backend';

type Rgb = [number, number, number];

export type FilledRegion = { count: number; mean: Rgb };

const SKIN_REGIONS_MODULE = '/src/features/face-finder/lib/skin-regions.ts';
const FILL_WIDTH_PX = 640;
const FILL_HEIGHT_PX = 480;
const FACE_LANDMARK_COUNT = 478;

const FIXED_LANDMARKS: Record<number, [number, number]> = {
  9: [0.440492, 0.070087],
  10: [0.442103, 0.02217],
  36: [0.397096, 0.152567],
  47: [0.415617, 0.12932],
  50: [0.373698, 0.147546],
  67: [0.3966, 0.023515],
  69: [0.399356, 0.042667],
  100: [0.407216, 0.133553],
  101: [0.393187, 0.138393],
  104: [0.38155, 0.044808],
  108: [0.418963, 0.044142],
  109: [0.417428, 0.021314],
  116: [0.359525, 0.121058],
  117: [0.372445, 0.122263],
  118: [0.381389, 0.126988],
  119: [0.396178, 0.126998],
  123: [0.3594, 0.141587],
  126: [0.415849, 0.139934],
  142: [0.40812, 0.145816],
  147: [0.359271, 0.162685],
  151: [0.441282, 0.045922],
  187: [0.366912, 0.169264],
  192: [0.364677, 0.194931],
  203: [0.402282, 0.166154],
  205: [0.383141, 0.163093],
  206: [0.393365, 0.175205],
  207: [0.375777, 0.177939],
  212: [0.382559, 0.202658],
  213: [0.359657, 0.181212],
  214: [0.373328, 0.206597],
  216: [0.385721, 0.185055],
  266: [0.479574, 0.157289],
  277: [0.462464, 0.13188],
  280: [0.503806, 0.154706],
  297: [0.488425, 0.028947],
  299: [0.484071, 0.047681],
  329: [0.470747, 0.13688],
  330: [0.484689, 0.143459],
  333: [0.501975, 0.05206],
  337: [0.464222, 0.04678],
  338: [0.467299, 0.02417],
  345: [0.520627, 0.129814],
  346: [0.506964, 0.129764],
  347: [0.497398, 0.133385],
  348: [0.482327, 0.131661],
  352: [0.519281, 0.150532],
  355: [0.461677, 0.142472],
  371: [0.469041, 0.149253],
  376: [0.518012, 0.17129],
  411: [0.509309, 0.17703],
  416: [0.509257, 0.202815],
  423: [0.473186, 0.170193],
  425: [0.493089, 0.169323],
  426: [0.481751, 0.180168],
  427: [0.499356, 0.184721],
  432: [0.490134, 0.208623],
  433: [0.515765, 0.189549],
  434: [0.499595, 0.213694],
  436: [0.488424, 0.190979],
};

export const BACKEND_FILL: Record<PatchName, FilledRegion> = {
  forehead: { count: 946, mean: [45.2949, 23.3541, 146.8457] },
  left_cheek: { count: 1117, mean: [60.5524, 78.2149, 110.0063] },
  right_cheek: { count: 1061, mean: [207.2875, 75.5137, 102.5862] },
};

export const FILL_MEAN_TOLERANCE = 0.001;

export function fillInBrowser(page: Page): Promise<Record<PatchName, FilledRegion | null>> {
  return page.evaluate(
    async ({ modulePath, marks, landmarkCount, width, height }) => {
      const regions = await import(modulePath);
      const data = new Uint8ClampedArray(width * height * 4);
      for (let y = 0; y < height; y += 1) {
        for (let x = 0; x < width; x += 1) {
          const at = (y * width + x) * 4;
          data[at] = x % 256;
          data[at + 1] = y % 256;
          data[at + 2] = (3 * x + 5 * y) % 256;
          data[at + 3] = 255;
        }
      }
      const landmarks = Array.from({ length: landmarkCount }, (_, index) => {
        const mark = marks[index];
        return mark === undefined ? { x: 0, y: 0 } : { x: mark[0], y: mark[1] };
      });
      const filled: Record<string, { count: number; mean: number[] } | null> = {};
      for (const name of ['forehead', 'left_cheek', 'right_cheek']) {
        const outline = regions.regionOutline(landmarks, regions.REGION_OUTLINES[name]);
        if (outline === null) {
          filled[name] = null;
          continue;
        }
        const read = new Set<number>();
        const watched = new Proxy(data, {
          get(target, key) {
            if (typeof key === 'string' && /^\d+$/.test(key)) {
              read.add(Math.floor(Number(key) / 4));
            }
            const value = Reflect.get(target, key);
            return typeof value === 'function' ? value.bind(target) : value;
          },
        });
        const corners = regions.pixelCorners(outline, width, height);
        const mean = regions.polygonMean({ data: watched, left: 0, top: 0, width, height }, corners);
        filled[name] = mean === null ? null : { count: read.size, mean: [...mean] };
      }
      return filled;
    },
    {
      modulePath: SKIN_REGIONS_MODULE,
      marks: FIXED_LANDMARKS,
      landmarkCount: FACE_LANDMARK_COUNT,
      width: FILL_WIDTH_PX,
      height: FILL_HEIGHT_PX,
    },
  ) as Promise<Record<PatchName, FilledRegion | null>>;
}
