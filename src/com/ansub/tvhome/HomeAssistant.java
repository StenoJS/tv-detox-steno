package com.ansub.tvhome;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

// A tiny Home Assistant REST client: reads entity states and calls services. All network work runs on
// one background thread; answers come back on the main thread. No library, no persistent connection:
// the home screen polls only while it is in front.
final class HomeAssistant {

    // One entity as the home screen needs it.
    static final class State {
        final String id, state, name, unit;
        State(String id, String state, String name, String unit) {
            this.id = id; this.state = state; this.name = name; this.unit = unit;
        }
    }

    interface StatesCallback { void done(Map<String, State> states, boolean reachable); }

    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final int TIMEOUT_MS = 4000;

    private HomeAssistant() {}

    // Fetches every entity in ids. reachable is false when Home Assistant could not be asked at all
    // (no network, wrong URL or token); then states is empty and callers keep what they had.
    static void fetch(final String url, final String token, final List<String> ids, final StatesCallback cb) {
        IO.execute(() -> {
            Map<String, State> out = new HashMap<>();
            boolean reachable = false;
            for (String id : new ArrayList<>(ids)) {
                try {
                    String body = request(url, token, "GET", "/api/states/" + id, null);
                    reachable = true;
                    if (body == null) continue; // 404: entity does not exist
                    JSONObject o = new JSONObject(body);
                    JSONObject a = o.optJSONObject("attributes");
                    String name = a != null ? a.optString("friendly_name", id) : id;
                    String unit = a != null ? a.optString("unit_of_measurement", "") : "";
                    out.put(id, new State(id, o.optString("state", "unknown"), name, unit));
                } catch (Exception e) {
                    // Keep going: one bad entity must not hide the others.
                }
            }
            final boolean ok = reachable;
            MAIN.post(() -> cb.done(out, ok));
        });
    }

    // What OK on a tile does, by the entity's domain. Returns false for domains that only show a value.
    static boolean press(final String url, final String token, final String id, final Runnable after) {
        String domain = id.contains(".") ? id.substring(0, id.indexOf('.')) : "";
        final String service;
        switch (domain) {
            case "switch": case "light": case "input_boolean": case "fan": case "media_player":
                service = domain + "/toggle"; break;
            case "script": case "scene":
                service = domain + "/turn_on"; break;
            case "button": case "input_button":
                service = domain + "/press"; break;
            case "automation":
                service = "automation/trigger"; break;
            case "cover":
                service = "cover/toggle"; break;
            default:
                return false;
        }
        IO.execute(() -> {
            try {
                request(url, token, "POST", "/api/services/" + service,
                        new JSONObject().put("entity_id", id).toString());
            } catch (Exception ignored) {}
            if (after != null) MAIN.postDelayed(after, 800);
        });
        return true;
    }

    // Returns the body, or null for a 404. Throws for anything else that is not 2xx.
    private static String request(String base, String token, String method, String path, String json) throws Exception {
        String b = base.endsWith("/") ? base.substring(0, base.length() - 1) : base;
        HttpURLConnection c = (HttpURLConnection) new URL(b + path).openConnection();
        try {
            c.setConnectTimeout(TIMEOUT_MS);
            c.setReadTimeout(TIMEOUT_MS);
            c.setRequestMethod(method);
            c.setRequestProperty("Authorization", "Bearer " + token);
            c.setRequestProperty("Content-Type", "application/json");
            if (json != null) {
                c.setDoOutput(true);
                try (OutputStream os = c.getOutputStream()) { os.write(json.getBytes(StandardCharsets.UTF_8)); }
            }
            int code = c.getResponseCode();
            if (code == 404) return null;
            if (code < 200 || code >= 300) throw new Exception("HTTP " + code);
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream bo = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                for (int n; (n = in.read(buf)) > 0; ) bo.write(buf, 0, n);
                return bo.toString("UTF-8");
            }
        } finally {
            c.disconnect();
        }
    }

    // A short, readable state for a tile: "Aan", "Uit", "21.5 °C", or the state as given.
    static String pretty(State s) {
        if (s == null) return "–";
        switch (s.state) {
            case "on": return "Aan";
            case "off": return "Uit";
            case "unavailable": return "Niet bereikbaar";
            case "unknown": return "";
            case "open": return "Open";
            case "closed": return "Dicht";
            case "playing": return "Speelt";
            case "paused": return "Gepauzeerd";
            case "idle": return "Stand-by";
        }
        String v = s.state;
        // Timestamps (button/scene states) are not useful on a tile.
        if (v.matches("\\d{4}-\\d{2}-\\d{2}T.*")) return "";
        return s.unit.isEmpty() ? v : v + " " + s.unit;
    }
}
