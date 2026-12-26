package r800.screentest;

/** How much of each colour to send to each pixel, so that a worn screen looks even. A pixel
 *  can only be made darker, never brighter than its full power. Either measured (a map of
 *  the wear made from photos) or a round patch with settings. */
public final class Correction {
    public static final String[] NAMES = {"Inside red", "Inside green", "Inside blue",
        "Outside red", "Outside green", "Outside blue", "Circle size", "Circle left-right",
        "Circle up-down", "Soft edge"};
    public static final int[] MIN = {15, 15, 15, 15, 15, 15, 20, -60, -60, 0};
    public static final int[] MAX = {100, 100, 100, 100, 100, 100, 180, 60, 60, 60};
    /** A first guess for one worn SM-R800: position and size measured in photos of a grey
     *  screen, colours estimated from them (blue worn most, so red and green come down). */
    public static final int[] START = {57, 48, 100, 55, 55, 55, 165, 5, -8, 12};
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

    /** The gains as the display composer reads them (src/hal/screenfix.h): R G B x for each
     *  pixel, gain = (byte + 1) / 256. */
    public byte[] gains(int w, int h) {
        byte[] g = new byte[w * h * 4];
        for (int y = 0, i = 0; y < h; y++)
            for (int x = 0; x < w; x++, i += 4) {
                int in = inside(x, y, w, h);
                for (int k = 0; k < 3; k++)
                    g[i + k] = (byte) Math.max(0, (v[k] * in + v[k + 3] * (256 - in) + 50) / 100 - 1);
                g[i + 3] = (byte) 255;
            }
        return g;
    }

    /** What the composer does to a frame, for a preview without it. */
    public static void apply(int[] px, byte[] g) {
        for (int i = 0, j = 0; i < px.length; i++, j += 4) {
            int p = px[i];
            px[i] = p & 0xff000000 | part(p >> 16 & 255, g[j]) << 16 | part(p >> 8 & 255, g[j + 1]) << 8
                | part(p & 255, g[j + 2]);
        }
    }

    private static int part(int c, byte g) {
        return (c * ((g & 255) + 1) + 128) >> 8;
    }
}
