package com.ansub.tvhome;

import android.service.dreams.DreamService;

// "Schilderij" as the TV's screensaver. The slideshow itself lives in ArtShow.
public class ArtDream extends DreamService {
    private ArtShow show;

    @Override
    public void onAttachedToWindow() {
        super.onAttachedToWindow();
        setInteractive(false);
        setFullscreen(true);
        setScreenBright(false); // a dimmer picture is kinder to an OLED panel
        show = new ArtShow(this);
        setContentView(show.build(getWindowManager().getDefaultDisplay()));
    }

    @Override
    public void onDreamingStarted() {
        super.onDreamingStarted();
        show.start();
    }

    @Override
    public void onDreamingStopped() {
        show.stop();
        super.onDreamingStopped();
    }

    @Override
    public void onDetachedFromWindow() {
        show.release();
        super.onDetachedFromWindow();
    }
}
