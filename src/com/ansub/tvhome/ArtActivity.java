package com.ansub.tvhome;

import android.app.Activity;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;

// The home screen's Schilderij button: the same slideshow as the screensaver, opened on demand.
// Apps may not start the TV's screensaver themselves, so this shows it as a screen of its own.
// Any key goes back to the home screen. The screen stays on while it runs, so the TV's own
// screensaver and sleep timer only take over after it is closed.
public class ArtActivity extends Activity {
    private ArtShow show;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_FULLSCREEN);
        show = new ArtShow(this);
        View root = show.build(getWindowManager().getDefaultDisplay());
        root.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        setContentView(root);
    }

    @Override protected void onResume() { super.onResume(); show.start(); }
    @Override protected void onPause() { show.stop(); super.onPause(); }
    @Override protected void onDestroy() { show.release(); super.onDestroy(); }

    @Override
    public boolean onKeyDown(int code, KeyEvent e) {
        // Volume and mute keep working; every other key closes the slideshow.
        if (code == KeyEvent.KEYCODE_VOLUME_UP || code == KeyEvent.KEYCODE_VOLUME_DOWN
                || code == KeyEvent.KEYCODE_VOLUME_MUTE) return super.onKeyDown(code, e);
        if (code != KeyEvent.KEYCODE_HOME) finish();
        return true;
    }
}
