package com.ansub.tvhome;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.os.Handler;
import android.os.Looper;
import android.service.dreams.DreamService;
import android.util.DisplayMetrics;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.Display;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Random;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

// "Schilderij": a screensaver that shows paintings from a server on the home network.
// The server (see art-server/) keeps the 4K files; the TV only ever holds the picture on screen.
// Settings come from the home screen's config, set at install time:
//   --es art_url http://<server>:18097   --es art_minutes 3   --es art_set all|art|space|earth
// OLED care: every picture slowly drifts and zooms, and changes every few minutes.
public class ArtDream extends DreamService {

    private static final int FADE_MS = 2500;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Random rnd = new Random();
    private final List<JSONObject> queue = new ArrayList<>();
    private ImageView front, back;
    private TextView caption;
    private String base;
    private int intervalMs, maxW, maxH;
    private boolean running;
    private final Runnable next = this::showNext;

    @Override
    public void onAttachedToWindow() {
        super.onAttachedToWindow();
        setInteractive(false);
        setFullscreen(true);
        setScreenBright(false); // a dimmer picture is kinder to an OLED panel

        SharedPreferences p = getSharedPreferences("config", 0);
        base = p.getString("art_url", "").replaceAll("/+$", "");
        int minutes = 3;
        try { minutes = Math.max(1, Integer.parseInt(p.getString("art_minutes", "3"))); } catch (Exception ignored) {}
        intervalMs = minutes * 60_000;

        // Decode at the panel's real size when the TV reports it (4K panels often run a 1080p UI).
        DisplayMetrics dm = getResources().getDisplayMetrics();
        maxW = dm.widthPixels; maxH = dm.heightPixels;
        try {
            Display.Mode m = getWindowManager().getDefaultDisplay().getMode();
            maxW = Math.max(maxW, m.getPhysicalWidth());
            maxH = Math.max(maxH, m.getPhysicalHeight());
        } catch (Exception ignored) {}

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        back = image(); front = image();
        root.addView(back, new FrameLayout.LayoutParams(-1, -1));
        root.addView(front, new FrameLayout.LayoutParams(-1, -1));
        caption = new TextView(this);
        caption.setTextSize(TypedValue.COMPLEX_UNIT_PX, dm.widthPixels / 64f);
        caption.setTextColor(0xB0FFFFFF);
        caption.setShadowLayer(8, 0, 2, 0xC0000000);
        caption.setAlpha(0f);
        FrameLayout.LayoutParams cp = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.START);
        cp.leftMargin = cp.bottomMargin = dm.widthPixels / 24;
        root.addView(caption, cp);
        if (base.isEmpty()) {
            caption.setText("Schilderij: geen art_url ingesteld");
            caption.setAlpha(1f);
        }
        setContentView(root);
    }

    private ImageView image() {
        ImageView iv = new ImageView(this);
        iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
        iv.setAlpha(0f);
        return iv;
    }

    @Override
    public void onDreamingStarted() {
        super.onDreamingStarted();
        running = true;
        if (!base.isEmpty()) showNext();
    }

    @Override
    public void onDreamingStopped() {
        running = false;
        main.removeCallbacks(next);
        super.onDreamingStopped();
    }

    @Override
    public void onDetachedFromWindow() {
        running = false;
        main.removeCallbacksAndMessages(null);
        io.shutdownNow();
        recycle(front); recycle(back);
        super.onDetachedFromWindow();
    }

    private void showNext() {
        if (!running) return;
        io.execute(() -> {
            JSONObject art = null;
            Bitmap bm = null;
            try {
                if (queue.isEmpty()) {
                    String set = getSharedPreferences("config", 0).getString("art_set", "");
                    String index = set.isEmpty() || set.equals("all") ? "/index.json" : "/index-" + set + ".json";
                    JSONArray a = new JSONArray(new String(get(base + index), "UTF-8"));
                    for (int i = 0; i < a.length(); i++) queue.add(a.getJSONObject(i));
                    Collections.shuffle(queue, rnd);
                }
                if (!queue.isEmpty()) {
                    art = queue.remove(0);
                    bm = decode(get(base + "/" + art.getString("file")));
                }
            } catch (Exception ignored) {}
            final JSONObject shown = art;
            final Bitmap pic = bm;
            main.post(() -> {
                if (!running) { if (pic != null) pic.recycle(); return; }
                if (pic != null) swap(pic, shown);
                // On a failure try again sooner, without a black screen in between.
                main.postDelayed(next, pic != null ? intervalMs : 30_000);
            });
        });
    }

    private void swap(Bitmap pic, JSONObject art) {
        final ImageView old = front;
        front = back; back = old;
        recycle(front);
        front.setImageBitmap(pic);
        front.bringToFront();
        caption.bringToFront();
        // Slow drift: start a little zoomed in, wander to a random corner over the whole interval.
        float s = 1.04f + rnd.nextFloat() * 0.04f;
        front.setScaleX(s); front.setScaleY(s);
        front.setTranslationX(0); front.setTranslationY(0);
        float dx = (rnd.nextFloat() - 0.5f) * front.getWidth() * (s - 1f);
        float dy = (rnd.nextFloat() - 0.5f) * front.getHeight() * (s - 1f);
        front.animate().alpha(1f).setDuration(FADE_MS).setListener(new AnimatorListenerAdapter() {
            @Override public void onAnimationEnd(Animator a) { old.setAlpha(0f); recycle(old); }
        }).start();
        front.animate().translationX(dx).translationY(dy).scaleX(1.02f).scaleY(1.02f)
                .setDuration(intervalMs + FADE_MS).setStartDelay(0);
        // Title for ten seconds, then only the picture.
        String t = art.optString("title", "");
        String by = art.optString("artist", "");
        String yr = art.optString("year", "");
        caption.setText(t + (by.isEmpty() ? "" : "\n" + by) + (yr.isEmpty() ? "" : ", " + yr));
        caption.animate().cancel();
        caption.setAlpha(0f);
        caption.animate().alpha(1f).setDuration(FADE_MS).withEndAction(() ->
                caption.animate().alpha(0f).setStartDelay(10_000).setDuration(FADE_MS).start()).start();
    }

    private static void recycle(ImageView iv) {
        if (iv == null) return;
        android.graphics.drawable.Drawable d = iv.getDrawable();
        iv.setImageDrawable(null);
        if (d instanceof android.graphics.drawable.BitmapDrawable) {
            Bitmap b = ((android.graphics.drawable.BitmapDrawable) d).getBitmap();
            if (b != null && !b.isRecycled()) b.recycle();
        }
    }

    // Decodes no larger than the panel, so a 4K file costs at most one 4K bitmap in memory.
    private Bitmap decode(byte[] data) {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data, 0, data.length, o);
        int sample = 1;
        while (o.outWidth / (sample * 2) >= maxW && o.outHeight / (sample * 2) >= maxH) sample *= 2;
        o = new BitmapFactory.Options();
        o.inSampleSize = sample;
        o.inPreferredConfig = Bitmap.Config.ARGB_8888;
        return BitmapFactory.decodeByteArray(data, 0, data.length, o);
    }

    private static byte[] get(String url) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(5000);
            c.setReadTimeout(20000);
            if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream bo = new ByteArrayOutputStream();
                byte[] buf = new byte[65536];
                for (int n; (n = in.read(buf)) > 0; ) bo.write(buf, 0, n);
                return bo.toByteArray();
            }
        } finally {
            c.disconnect();
        }
    }
}
