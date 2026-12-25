package r800.screentest;

/** A round patch of the screen that shows colours differently from the rest: how much of
 *  each colour to send to either side of its edge so that both look alike. A pixel can only
 *  be made darker, never brighter than its full power. */
public final class Correction {
    public static final String[] NAMES = {"Inside red", "Inside green", "Inside blue",
        "Outside red", "Outside green", "Outside blue", "Circle size", "Circle left-right",
        "Circle up-down", "Soft edge"};
    public static final int[] MIN = {0, 0, 0, 0, 0, 0, 20, -60, -60, 0};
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

    public void apply(int[] px, int w, int h) {
        for (int y = 0, i = 0; y < h; y++)
            for (int x = 0; x < w; x++, i++) {
                int in = inside(x, y, w, h), p = px[i];
                px[i] = p & 0xff000000 | part(p >> 16 & 255, 0, in) << 16 | part(p >> 8 & 255, 1, in) << 8
                    | part(p & 255, 2, in);
            }
    }

    private int part(int c, int k, int in) {
        return (c * (v[k] * in + v[k + 3] * (256 - in)) + 12800) / 25600;
    }
}
