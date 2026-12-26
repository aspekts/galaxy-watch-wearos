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
    private static final int SWITCH = 0, RED = 1, GREY = 4, PICTURE = 5, ADJUST = 6, PAGES = 7;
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
        for (int i = 0; i < fix.v.length; i++) fix.v[i] = prefs.getInt("y" + i, fix.v[i]);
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
        return fix.file(w, h, measured != null && measured.length == w * h * 4 ? measured : null);
    }

    /** Tell the composer. It looks at the file with every frame, so draw one afterwards. */
    private void write(boolean use) {
        int w = screen.getWidth(), h = screen.getHeight();
        File f = new File(getFilesDir(), "gains"), t = new File(getFilesDir(), "gains.new");
        if (!use) { f.delete(); return; }
        if (w == 0) return;
        try (FileOutputStream o = new FileOutputStream(t)) {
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
        for (int i = 0; i < fix.v.length; i++) e.putInt("y" + i, fix.v[i]);
        e.apply();
        Log.i("r800screentest", "on " + on + " values " + Arrays.toString(fix.v));
    }

    private final class Screen extends View {
        int page, setting = Correction.WARM;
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
                    else if (page < PICTURE) page++;
                    else if (page == PICTURE) return true;
                    else {
                        int n = measured != null ? Correction.ROUND : Correction.NAMES.length;
                        setting = (setting + (e.getX() < getWidth() / 2f ? n - 1 : 1)) % n;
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
                    if (!plain()) { held = true; changed(); }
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
            } else if (page == PICTURE) {
                picture(c, w, h);
            } else {
                text(c, 14, .42f, Correction.NAMES[setting]);
                text(c, 7, .57f, use ? fix.v[setting] + (setting < 6 ? "%" : "") : "OFF");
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

        /** Things a watch shows: greys, colours, a dark face. */
        private void picture(Canvas c, int w, int h) {
            int[] col = {0xffea4335, 0xfffbbc04, 0xff34a853, 0xff4285f4, 0xffa142f4, 0xff24c1e0};
            c.drawColor(Color.BLACK);
            for (int i = 0; i < 12; i++) {
                paint.setColor(Color.rgb(i * 23, i * 23, i * 23));
                c.drawRect(w * (.14f + i * .06f), h * .3f, w * (.2f + i * .06f), h * .4f, paint);
            }
            for (int i = 0; i < 6; i++) {
                paint.setColor(col[i]);
                c.drawCircle(w * (.2f + i * .12f), h * .5f, w * .05f, paint);
            }
            paint.setColor(0xff303134);
            c.drawRoundRect(w * .14f, h * .59f, w * .86f, h * .77f, h * .09f, h * .09f, paint);
            paint.setColor(Color.WHITE);
            text(c, 7, .24f, "10:09");
            text(c, 16, .7f, "Notification");
            paint.setColor(0xff8ab4f8);
            text(c, 16, .86f, "Blue text");
        }

        private void text(Canvas c, float size, float y, String s) {
            paint.setTextSize(getHeight() / size);
            c.drawText(s, getWidth() / 2f, getHeight() * y, paint);
        }
    }
}
