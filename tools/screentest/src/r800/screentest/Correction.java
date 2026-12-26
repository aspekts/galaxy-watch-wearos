package r800.screentest;

/** What the display composer needs to make a worn screen look even (src/hal/screenfix.h),
 *  and the same arithmetic for a preview. A pixel can only be made darker, never brighter
 *  than its full power. The gain of each pixel is either measured (a map made from photos)
 *  or a round patch with settings. */
public final class Correction {
    public static final int BRIGHT = 0, WARM = 1, BLUE = 2, LIFT = 3, ROUND = 4;
    public static final String[] NAMES = {"Brightness", "Warm white", "Blue left", "Show blue",
        "Rim red", "Rim green", "Circle size", "Circle left-right", "Circle up-down", "Soft edge"};
    public static final int[] MIN = {30, 0, 6, 0, 30, 30, 20, -60, -60, 0};
    public static final int[] MAX = {100, 75, 100, 75, 100, 100, 180, 60, 60, 60};
    /** For one worn SM-R800, from photos: about a hundredth of its blue light is left in the
     *  middle, 12 % of the picture's scale. */
    public static final int[] START = {100, 26, 12, 62, 90, 94, 165, 5, -8, 12};
    public static final int HEAD = 16;
    public final int[] v = START.clone();

    public void add(int setting, int by) {
        v[setting] = Math.max(MIN[setting], Math.min(MAX[setting], v[setting] + by));
    }

    /** 0 outside the circle, 256 inside, in between across the soft edge. */
    int inside(int x, int y, int w, int h) {
        double dx = x + .5 - w / 2.0 - v[7], dy = y + .5 - h / 2.0 - v[8], d = Math.sqrt(dx * dx + dy * dy);
        double t = v[9] == 0 ? (d <= v[6] ? 1 : 0) : (v[6] + v[9] / 2.0 - d) / v[9];
        return (int) Math.round(256 * Math.max(0, Math.min(1, t)));
    }

    /** The composer's file. measured: four bytes for each pixel, or null: red gain, green gain,
     *  blue gain against the weakest parts of the middle, and how much the pixel belongs to
     *  the middle, where blue is worn. */
    public byte[] file(int w, int h, byte[] measured) {
        byte[] f = new byte[HEAD + w * h * 4];
        System.arraycopy("R8GAIN2\n".getBytes(), 0, f, 0, 8);
        // blue is raised until it keeps up with red and green, or is at full power
        f[8] = (byte) Math.max(16, Math.min(255, 16 * v[BRIGHT] / v[BLUE]));
        f[9] = (byte) (v[WARM] * 256 / 100);
        f[10] = (byte) (v[LIFT] * 256 / 100);
        for (int y = 0, i = 0, o = HEAD; y < h; y++)
            for (int x = 0; x < w; x++, i += 4, o += 4) {
                int in = measured == null ? inside(x, y, w, h) : 0;
                for (int k = 0; k < 2; k++)
                    f[o + k] = gain(measured != null ? ((measured[i + k] & 255) + 1) * v[BRIGHT] / 100
                        : (100 * in + v[ROUND + k] * (256 - in)) * v[BRIGHT] / 10000);
                double most = v[BLUE] / 100.0, detail = 1;
                if (measured != null) {
                    in = (measured[i + 3] & 255) * 256 / 255;
                    detail = ((measured[i + 2] & 255) + 1) / 256.0;
                }
                // what blue can show here, as a share of the rim; bring it to what the weakest can
                double can = (1 - in / 256.0) + in / 256.0 * most / detail;
                f[o + 2] = gain((int) Math.round(256 * Math.min(1, most / can)));
                f[o + 3] = (byte) 255;
            }
        return f;
    }

    private static byte gain(int g) { return (byte) Math.max(0, Math.min(255, g - 1)); }

    /** What the composer does to a frame. */
    public static void apply(int[] px, byte[] f) {
        int boost = f[8] & 255, warm = f[9] & 255, lift = f[10] & 255, knee = 255 * 16 / boost;
        for (int i = 0, j = HEAD; i < px.length; i++, j += 4) {
            int p = px[i], r = p >> 16 & 255, g = p >> 8 & 255, b = p & 255;
            int miss = Math.max(0, Math.min(b - knee, r));
            g = Math.max(g - (miss * warm + 128 >> 8), b * (lift * 5 / 8) + 128 >> 8);
            r = Math.max(r, b * lift + 128 >> 8);
            b = Math.min(255, b * boost + 8 >> 4);
            px[i] = p & 0xff000000 | part(r, f[j]) << 16 | part(g, f[j + 1]) << 8 | part(b, f[j + 2]);
        }
    }

    private static int part(int c, byte g) { return c * ((g & 255) + 1) + 128 >> 8; }
}
