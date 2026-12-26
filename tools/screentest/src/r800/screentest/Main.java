package r800.screentest;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.os.Bundle;
import android.util.Log;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;

/** Correction of a worn screen: on or off, pages to photograph for measuring the wear, and
 *  settings by hand. With our display composer it works for the whole watch: it follows the
 *  file files/gains of this app. With another one this app only shows a preview.
 *  Tap or swipe left: next page. Top button: leave. */
public final class Main extends Activity {
    private static final int SWITCH = 0, RED = 1, GREY = 4, ADJUST = 5, PAGES = 6;
    /** Plain colours below full power: a camera must not overexpose them. */
    private static final int LEVEL = 80;
    private final Correction fix = new Correction();
    private SharedPreferences prefs;
    private boolean on, wholeWatch;
    private byte[] measured;
    private Screen screen;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getPreferences(MODE_PRIVATE);
        for (int i = 0; i < fix.v.length; i++) fix.v[i] = prefs.getInt("x" + i, fix.v[i]);
        on = prefs.getBoolean("on", true);
        wholeWatch = "ready".equals(property("debug.r800.screenfix"));
        measured = asset("gains");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        screen = new Screen(this);
        screen.page = Math.floorMod(getIntent().getIntExtra("page", 0), PAGES);
        setContentView(screen);
        Log.i("r800screentest", "composer " + (wholeWatch ? "ready" : "without correction")
            + ", map " + (measured != null ? "measured" : "round"));
    }

    @Override protected void onResume() { super.onResume(); screen.changed(); }

    /** The plain colours are shown uncorrected, but only as long as they are on screen. */
    @Override protected void onPause() { super.onPause(); write(on); }

    private static String property(String name) {
        try (InputStream in = new ProcessBuilder("/system/bin/getprop", name).start().getInputStream()) {
            byte[] b = new byte[92];
            int n = in.read(b);
            return n > 0 ? new String(b, 0, n).trim() : "";
        } catch (IOException e) {
            return "";
        }
    }

    private byte[] asset(String name) {
        try (InputStream in = getAssets().open(name)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[65536];
            for (int n; (n = in.read(b)) > 0; ) o.write(b, 0, n);
            return o.toByteArray();
        } catch (IOException e) {
            return null;
        }
    }

    private byte[] gains(int w, int h) {
        return measured != null && measured.length == w * h * 4 ? fix.gains(measured) : fix.gains(w, h);
    }

    /** Tell the composer. It looks at the file with every frame, so draw one afterwards. */
    private void write(boolean use) {
        int w = screen.getWidth(), h = screen.getHeight();
        File f = new File(getFilesDir(), "gains"), t = new File(getFilesDir(), "gains.new");
        if (!use) { f.delete(); return; }
        if (w == 0) return;
        try (FileOutputStream o = new FileOutputStream(t)) {
            o.write("R8GAIN1\n".getBytes());
            o.write(gains(w, h));
        } catch (IOException e) {
            Log.e("r800screentest", "gains", e);
            return;
        }
        // the composer runs as another user: let it through to this one file
        getDataDir().setExecutable(true, false);
        getFilesDir().setExecutable(true, false);
        t.setReadable(true, false);
        if (!t.renameTo(f)) Log.e("r800screentest", "could not replace " + f);
    }

    private void save() {
        SharedPreferences.Editor e = prefs.edit().putBoolean("on", on);
        for (int i = 0; i < fix.v.length; i++) e.putInt("x" + i, fix.v[i]);
        e.apply();
        Log.i("r800screentest", "on " + on + " values " + Arrays.toString(fix.v));
    }

    private final class Screen extends View {
        int page, setting = Correction.ALL + 1;
        private boolean held;
        private float left;
        private Bitmap bmp;
        private int[] px;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final GestureDetector touch;

        Screen(Context c) {
            super(c);
            paint.setTextAlign(Paint.Align.CENTER);
            touch = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
                @Override public boolean onDown(MotionEvent e) { left = 0; return true; }
                @Override public boolean onSingleTapUp(MotionEvent e) {
                    if (page == SWITCH) on = !on;
                    else if (page != ADJUST) page++;
                    else {
                        int first = measured != null ? Correction.ALL : 0, n = Correction.NAMES.length - first;
                        setting = first + (setting - first + (e.getX() < getWidth() / 2f ? n - 1 : 1)) % n;
                    }
                    save();
                    changed();
                    return true;
                }
                @Override public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) {
                    if (page != ADJUST || Math.abs(dx) > Math.abs(dy)) return true;
                    left += dy / 4;
                    int by = (int) left;
                    left -= by;
                    fix.add(setting, by);
                    invalidate();
                    return true;
                }
                @Override public boolean onFling(MotionEvent a, MotionEvent b, float vx, float vy) {
                    if (vx < 0 && -vx > 2 * Math.abs(vy)) { page = (page + 1) % PAGES; changed(); }
                    return true;
                }
                @Override public void onLongPress(MotionEvent e) {
                    if (page == SWITCH || page == ADJUST) { held = true; changed(); }
                }
            });
        }

        boolean plain() { return page >= RED && page <= GREY; }

        void changed() {
            WindowManager.LayoutParams p = getWindow().getAttributes();
            p.screenBrightness = plain() ? .5f : WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE;
            getWindow().setAttributes(p);
            if (getWidth() > 0) write(on && !held && !plain());
            invalidate();
            postInvalidateDelayed(150);
        }

        @Override protected void onSizeChanged(int w, int h, int ow, int oh) { changed(); }

        @Override public boolean onTouchEvent(MotionEvent e) {
            boolean r = touch.onTouchEvent(e);
            if (e.getAction() == MotionEvent.ACTION_UP || e.getAction() == MotionEvent.ACTION_CANCEL) {
                boolean was = held;
                held = false;
                if (page == ADJUST) save();
                if (was || page == ADJUST) changed();
            }
            return r;
        }

        /** A plain colour with four dots to line the photo up by, one more to tell its top
         *  left, and four squares of a known darker shade to work out the camera's curve. */
        private void plainColour(Canvas c, int w, int h) {
            int k = page - RED;
            c.drawColor(shade(k, LEVEL));
            float s = w / 360f;
            paint.setColor(Color.BLACK);
            for (int i = 0; i < 4; i++)
                c.drawCircle(w / 2f + (i % 2 == 0 ? -100 : 100) * s, h / 2f + (i < 2 ? -100 : 100) * s, 6 * s, paint);
            c.drawCircle(w / 2f - 75 * s, h / 2f - 100 * s, 6 * s, paint);
            paint.setColor(shade(k, LEVEL * 7 / 10));
            for (int i = 0; i < 4; i++) {
                float x = w / 2f + (i % 2 == 0 ? -50 : 50) * s, y = h / 2f + (i < 2 ? -50 : 50) * s;
                c.drawRect(x - 12 * s, y - 12 * s, x + 12 * s, y + 12 * s, paint);
            }
        }

        private int shade(int k, int l) {
            return k == 3 ? Color.rgb(l, l, l) : Color.rgb(k == 0 ? l : 0, k == 1 ? l : 0, k == 2 ? l : 0);
        }

        @Override protected void onDraw(Canvas canvas) {
            int w = getWidth(), h = getHeight();
            if (plain()) { plainColour(canvas, w, h); return; }
            if (bmp == null || bmp.getWidth() != w || bmp.getHeight() != h) {
                bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                px = new int[w * h];
            }
            Canvas c = new Canvas(bmp);
            c.drawColor(0xffe6e6e6);
            paint.setColor(0xff808080);
            c.drawRect(0, h * .7f, w, h, paint);
            paint.setColor(Color.BLACK);
            boolean use = on && !held;
            if (page == SWITCH) {
                text(c, 14, .36f, "Screen correction");
                text(c, 6, .55f, use ? "ON" : "OFF");
                text(c, 24, .64f, wholeWatch ? "tap: on/off   hold: compare" : "preview: only in this app");
                text(c, 24, .78f, "swipe left: photos");
            } else {
                text(c, 14, .42f, Correction.NAMES[setting]);
                text(c, 7, .57f, use ? fix.v[setting] + (setting < 6 || setting >= Correction.ALL ? "%" : "") : "OFF");
                text(c, 24, .64f, "tap a side: setting   drag up/down: value");
                text(c, 24, .76f, "hold: compare without");
            }
            if (use && !wholeWatch) {
                bmp.getPixels(px, 0, w, 0, 0, w, h);
                Correction.apply(px, gains(w, h));
                bmp.setPixels(px, 0, w, 0, 0, w, h);
            }
            canvas.drawBitmap(bmp, 0, 0, null);
        }

        private void text(Canvas c, float size, float y, String s) {
            paint.setTextSize(getHeight() / size);
            c.drawText(s, getWidth() / 2f, getHeight() * y, paint);
        }
    }
}
