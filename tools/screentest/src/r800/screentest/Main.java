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
import java.util.Arrays;

/** Plain colours, to see what each part of the screen can still show, then a preview of a
 *  correction. It changes nothing outside this app. Top button: leave. */
public final class Main extends Activity {
    private static final int[] COLOURS = {Color.WHITE, Color.RED, Color.GREEN, Color.BLUE, 0xff808080};
    private static final String[] COLOUR_NAMES = {"White", "Red", "Green", "Blue", "Grey"};
    private final Correction fix = new Correction();
    private SharedPreferences prefs;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getPreferences(MODE_PRIVATE);
        for (int i = 0; i < fix.v.length; i++) fix.v[i] = prefs.getInt("v" + i, fix.v[i]);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        WindowManager.LayoutParams p = getWindow().getAttributes();
        p.screenBrightness = 1f;
        getWindow().setAttributes(p);
        Screen s = new Screen(this);
        s.page = getIntent().getIntExtra("page", 0);
        setContentView(s);
    }

    private void save() {
        SharedPreferences.Editor e = prefs.edit();
        for (int i = 0; i < fix.v.length; i++) e.putInt("v" + i, fix.v[i]);
        e.apply();
        Log.i("r800screentest", "values " + Arrays.toString(fix.v));
    }

    private final class Screen extends View {
        int page, setting = 1;
        private boolean off;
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
                    if (page < COLOURS.length) page++;
                    else {
                        int n = Correction.NAMES.length;
                        setting = (setting + (e.getX() < getWidth() / 2f ? n - 1 : 1)) % n;
                    }
                    invalidate();
                    return true;
                }
                @Override public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) {
                    if (page < COLOURS.length) return true;
                    left += dy / 4;
                    int by = (int) left;
                    left -= by;
                    fix.add(setting, by);
                    invalidate();
                    return true;
                }
                @Override public void onLongPress(MotionEvent e) { off = page >= COLOURS.length; invalidate(); }
            });
        }

        @Override public boolean onTouchEvent(MotionEvent e) {
            boolean r = touch.onTouchEvent(e);
            if (e.getAction() == MotionEvent.ACTION_UP || e.getAction() == MotionEvent.ACTION_CANCEL) {
                if (off) { off = false; invalidate(); }
                if (page >= COLOURS.length) save();
            }
            return r;
        }

        @Override protected void onDraw(Canvas canvas) {
            int w = getWidth(), h = getHeight();
            if (page < COLOURS.length) {
                canvas.drawColor(COLOURS[page]);
                paint.setColor(page == 0 || page == 2 ? Color.BLACK : Color.WHITE);
                paint.setTextSize(h / 18f);
                canvas.drawText(COLOUR_NAMES[page] + " - tap for next", w / 2f, h * .55f, paint);
                return;
            }
            if (bmp == null || bmp.getWidth() != w || bmp.getHeight() != h) {
                bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                px = new int[w * h];
            }
            Canvas c = new Canvas(bmp);
            c.drawColor(0xffe6e6e6);
            paint.setColor(0xff808080);
            c.drawRect(0, h * .7f, w, h, paint);
            paint.setColor(Color.BLACK);
            paint.setTextSize(h / 14f);
            c.drawText(Correction.NAMES[setting], w / 2f, h * .42f, paint);
            paint.setTextSize(h / 7f);
            c.drawText(off ? "OFF" : fix.v[setting] + (setting < 6 ? "%" : ""), w / 2f, h * .57f, paint);
            paint.setTextSize(h / 24f);
            c.drawText("tap a side: setting   drag up/down: value", w / 2f, h * .64f, paint);
            c.drawText("hold: compare without", w / 2f, h * .76f, paint);
            if (!off) {
                bmp.getPixels(px, 0, w, 0, 0, w, h);
                fix.apply(px, w, h);
                bmp.setPixels(px, 0, w, 0, 0, w, h);
            }
            canvas.drawBitmap(bmp, 0, 0, null);
        }
    }
}
