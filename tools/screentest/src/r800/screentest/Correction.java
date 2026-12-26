package r800.screentest;

/** How much of each colour to send to each pixel, so that a worn screen looks even. A pixel
 *  can only be made darker, never brighter than its full power. Either measured (a map of
 *  the wear made from photos) or a round patch with settings. */
public final class Correction {
    public static final String[] NAMES = {"Inside red", "Inside green", "Inside blue",
        "Outside red", "Outside green", "Outside blue", "Circle size", "Circle left-right",
        "Circle up-down", "Soft edge", "All red", "All green", "All blue"};
    /** From this setting on they also apply to a measured map. */
    public static final int ALL = 10;
    public static final int[] MIN = {15, 15, 15, 15, 15, 15, 20, -60, -60, 0, 15, 15, 15};
    public static final int[] MAX = {100, 100, 100, 100, 100, 100, 180, 60, 60, 60, 100, 100, 100};
    /** A first guess for one worn SM-R800, from photos. Its middle has about a hundredth of
     *  its blue left: white is out of reach there. So the rim gives up its blue as well, and
     *  green comes down until the whole screen is one warm tone, like a lamp, not green. */
    public static final int[] START = {100, 100, 100, 85, 78, 15, 165, 5, -8, 12, 100, 66, 100};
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
                    g[i + k] = (byte) Math.max(0, ((v[k] * in + v[k + 3] * (256 - in)) * v[ALL + k] + 5000) / 10000 - 1);
                g[i + 3] = (byte) 255;
            }
        return g;
    }

    /** A measured map with the settings for the whole screen. */
    public byte[] gains(byte[] measured) {
        byte[] g = measured.clone();
        for (int i = 0; i < g.length; i++)
            if (i % 4 < 3) g[i] = (byte) Math.max(0, (((g[i] & 255) + 1) * v[ALL + i % 4] + 50) / 100 - 1);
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
