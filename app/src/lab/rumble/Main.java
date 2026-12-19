package lab.rumble;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;
import android.hardware.SensorManager;
import android.hardware.input.InputManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.VibratorManager;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;

// G8 Lab: a WebView UI (assets/web) over a small native bridge: pad list, rumble, accelerometer trials,
// GameSir vendor channel (Android mode: firmware test pulses, rumble range), on-phone firmware build. Remote control for tests: adb shell am start -n lab.rumble/.Main --es js "<js>"
public class Main extends Activity implements InputManager.InputDeviceListener {
    WebView web;
    Meter meter;
    Gcm gcm;
    Handler work, main;
    volatile CountDownLatch permWait; // a USB permission dialog is open
    static final String ACTION_PERM = "lab.rumble.USB_PERMISSION";

    final BroadcastReceiver usb = new BroadcastReceiver() {
        @Override
        public void onReceive(Context c, Intent i) {
            if (ACTION_PERM.equals(i.getAction())) {
                CountDownLatch l = permWait;
                if (l != null) l.countDown();
                return;
            }
            if (UsbManager.ACTION_USB_DEVICE_DETACHED.equals(i.getAction())) gcm.close();
            event("usb", "{}");
        }
    };
    volatile boolean abort;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        main = new Handler(Looper.getMainLooper());
        HandlerThread t = new HandlerThread("work");
        t.start();
        work = new Handler(t.getLooper());
        meter = new Meter(getSystemService(SensorManager.class));
        gcm = new Gcm(getSystemService(UsbManager.class));
        IntentFilter f = new IntentFilter(ACTION_PERM);
        f.addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED);
        f.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);
        registerReceiver(usb, f, Context.RECEIVER_EXPORTED); // attach/detach come from the system
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        web.setBackgroundColor(0xFF20262E);
        web.addJavascriptInterface(new Bridge(), "G8");
        web.setWebChromeClient(new WebChromeClient() { // console.log -> logcat G8Lab (adb measurements, debugging)
            @Override
            public boolean onConsoleMessage(ConsoleMessage m) { Log.i("G8Lab", m.message()); return true; }
        });
        web.loadUrl("file:///android_asset/web/index.html");
        setContentView(web);
        web.requestFocus(); // so focus() from JS shows the gamepad focus ring
        getSystemService(InputManager.class).registerInputDeviceListener(this, main);
        handleIntent(getIntent());
    }

    @Override
    public void onWindowFocusChanged(boolean f) {
        super.onWindowFocusChanged(f);
        if (!f) return;
        WindowInsetsController c = getWindow().getInsetsController();
        if (c == null) return;
        c.hide(WindowInsets.Type.systemBars());
        c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        handleIntent(i);
    }

    void handleIntent(Intent i) {
        String js = i == null ? null : i.getStringExtra("js");
        if (js == null) return;
        i.removeExtra("js");
        main.postDelayed(() -> web.evaluateJavascript(js, null), 1500);
    }

    @Override
    protected void onDestroy() { unregisterReceiver(usb); gcm.close(); super.onDestroy(); }

    @Override
    protected void onResume() { super.onResume(); meter.start(); }

    @Override
    protected void onPause() { super.onPause(); meter.stop(); }

    // Gamepad buttons drive the UI (D-pad focus, A press, B back, LB/RB screens); touch keeps working.
    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        String k;
        switch (e.getKeyCode()) {
            case KeyEvent.KEYCODE_DPAD_UP: k = "up"; break;
            case KeyEvent.KEYCODE_DPAD_DOWN: k = "down"; break;
            case KeyEvent.KEYCODE_DPAD_LEFT: k = "left"; break;
            case KeyEvent.KEYCODE_DPAD_RIGHT: k = "right"; break;
            case KeyEvent.KEYCODE_BUTTON_A: case KeyEvent.KEYCODE_DPAD_CENTER: k = "a"; break;
            case KeyEvent.KEYCODE_BUTTON_B: case KeyEvent.KEYCODE_BACK: k = "b"; break;
            case KeyEvent.KEYCODE_BUTTON_X: k = "x"; break;
            case KeyEvent.KEYCODE_BUTTON_Y: k = "y"; break;
            case KeyEvent.KEYCODE_BUTTON_L1: k = "lb"; break;
            case KeyEvent.KEYCODE_BUTTON_R1: k = "rb"; break;
            default: return super.dispatchKeyEvent(e);
        }
        if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) event("key", JSONObject.quote(k));
        return true;
    }

    @Override
    public void onInputDeviceAdded(int id) { event("pads", pads().toString()); }

    @Override
    public void onInputDeviceRemoved(int id) { event("pads", pads().toString()); }

    @Override
    public void onInputDeviceChanged(int id) { event("pads", pads().toString()); }

    void event(String name, String json) {
        main.post(() -> web.evaluateJavascript("window.G8ev && G8ev(" + JSONObject.quote(name) + "," + json + ")", null));
    }

    void reply(String id, Object json) {
        main.post(() -> web.evaluateJavascript("G8cb(" + JSONObject.quote(id) + "," + json + ")", null));
    }

    static String err(Exception e) {
        try { return new JSONObject().put("error", e.getMessage() == null ? e.toString() : e.getMessage()).toString(); }
        catch (Exception x) { return "{\"error\":\"?\"}"; }
    }

    /** External gamepads with their USB identity and vibrators. */
    JSONArray pads() {
        JSONArray a = new JSONArray();
        try {
            for (int id : InputDevice.getDeviceIds()) {
                InputDevice d = InputDevice.getDevice(id);
                if (d == null || !d.isExternal()) continue;
                if ((d.getSources() & InputDevice.SOURCE_GAMEPAD) != InputDevice.SOURCE_GAMEPAD) continue;
                VibratorManager m = d.getVibratorManager();
                JSONArray v = new JSONArray();
                for (int vid : m.getVibratorIds()) v.put(vid);
                a.put(new JSONObject().put("id", id).put("name", d.getName())
                        .put("vid", d.getVendorId()).put("pid", d.getProductId()).put("vibrators", v));
            }
        } catch (Exception ignored) {}
        return a;
    }

    VibratorManager rumblePad() {
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null || !d.isExternal()) continue;
            if ((d.getSources() & InputDevice.SOURCE_GAMEPAD) != InputDevice.SOURCE_GAMEPAD) continue;
            if (d.getVibratorManager().getVibratorIds().length > 0) return d.getVibratorManager();
        }
        return null;
    }

    /** USB permission for d, asking with the system dialog if needed. Blocks: call on the work thread. */
    void perm(UsbDevice d) throws Exception {
        UsbManager um = getSystemService(UsbManager.class);
        if (um.hasPermission(d)) return;
        permWait = new CountDownLatch(1);
        Intent i = new Intent(ACTION_PERM).setPackage(getPackageName());
        um.requestPermission(d, PendingIntent.getBroadcast(this, 0, i, PendingIntent.FLAG_MUTABLE));
        permWait.await(120, TimeUnit.SECONDS);
        permWait = null;
        if (!um.hasPermission(d)) throw new IllegalStateException(L.t("нет разрешения на USB", "no USB permission"));
    }

    /** Opens the vendor channel, asking for USB permission first if needed; replies {ok} or {error}. */
    void connect(String id) {
        try {
            UsbDevice d = gcm.find();
            if (d == null) throw new IllegalStateException(L.t("геймпад не в режиме Android (M + Home + A)", "the controller is not in Android mode (M + Home + A)"));
            perm(d);
            gcm.open(d);
            reply(id, "{\"ok\":true}");
        } catch (Exception e) { reply(id, err(e)); }
    }

    UsbDevice waitUsb(int pid, long ms) throws InterruptedException {
        UsbManager um = getSystemService(UsbManager.class);
        for (long end = System.currentTimeMillis() + ms; System.currentTimeMillis() < end; Thread.sleep(500)) {
            UsbDevice d = Flasher.find(um, pid);
            if (d != null) return d;
        }
        return null;
    }

    /** The pad in Android mode (with its firmware marker: bcdDevice, 0x95xx for G8 Lab's firmware) or the loader. */
    JSONObject fwState() throws Exception {
        UsbManager um = getSystemService(UsbManager.class);
        if (Flasher.find(um, Flasher.PID_LOADER) != null) return new JSONObject().put("mode", "loader");
        UsbDevice d = Flasher.find(um, Flasher.PID_ANDROID);
        if (d == null) return new JSONObject();
        String v = d.getVersion(), name = d.getProductName();
        int ver = -1;
        try { ver = Integer.parseInt(v.replace(".", ""), 16); } catch (Exception ignored) {}
        return new JSONObject().put("mode", "android").put("ver", ver).put("name", name == null ? "" : name)
                .put("g8", name == null || name.contains("G8") && name.contains("MFi"));
    }

    /** Edits as [["220c8","5944..."],..] (area offset, hex bytes). */
    static void edits(JSONArray ed, List<int[]> offs, List<byte[]> data) throws Exception {
        for (int i = 0; i < ed.length(); i++) {
            JSONArray e = ed.getJSONArray(i);
            String hex = e.getString(1);
            byte[] bytes = new byte[hex.length() / 2];
            for (int j = 0; j < bytes.length; j++) bytes[j] = (byte) Integer.parseInt(hex.substring(2 * j, 2 * j + 2), 16);
            offs.add(new int[]{Integer.parseInt(e.getString(0), 16)});
            data.add(bytes);
        }
    }

    void progress(String id, String step, float done) {
        try { reply(id, new JSONObject().put("progress", done).put("step", step)); } catch (Exception ignored) {}
    }

    /**
     * Builds ota.bin from the official 9011 (downloads it first if needed), puts the pad into its loader with the
     * vendor command 03 01 (as GameSir's app does) and writes it. Replies progress, then {done}, {mismatch} or {error}.
     */
    void flash(String id, JSONObject o) {
        try {
            if (!Firmware.cached(this).exists()) {
                progress(id, L.t("Скачиваю официальную прошивку 9011", "Downloading the official 9011 firmware"), 0);
                Firmware.download(this, (done, total) -> progress(id, L.t("Скачиваю официальную прошивку 9011", "Downloading the official 9011 firmware"), total > 0 ? (float) done / total : 0));
            }
            List<int[]> offs = new ArrayList<>();
            List<byte[]> data = new ArrayList<>();
            edits(o.getJSONArray("edits"), offs, data);
            byte[] ota = Firmware.ota(this, offs, data);
            UsbManager um = getSystemService(UsbManager.class);
            UsbDevice loader = Flasher.find(um, Flasher.PID_LOADER);
            if (loader == null) {
                UsbDevice d = gcm.find();
                if (d == null || d.getProductId() != Flasher.PID_ANDROID)
                    throw new IllegalStateException(L.t("пульт не в режиме Android: переключи его и попробуй снова", "the controller is not in Android mode: switch it and try again"));
                JSONObject f = fwState();
                if (!f.optBoolean("g8")) throw new IllegalStateException(L.t("это не G8+ MFi: ", "this is not a G8+ MFi: ") + f.optString("name"));
                progress(id, L.t("Разрешение на USB для пульта", "USB access for the controller"), 0);
                perm(d);
                gcm.open(d);
                gcm.send(new byte[]{3, 1}); // GameSir's "switch to OTA": the pad restarts as the loader 3537:2001
                gcm.close();
                progress(id, L.t("Жду загрузчик пульта", "Waiting for the controller's loader"), 0);
                loader = waitUsb(Flasher.PID_LOADER, 15000);
                if (loader == null) throw new IllegalStateException(L.t("пульт не перешёл в режим прошивки; в нём ничего не менялось", "the controller did not enter its loader; nothing was changed"));
            }
            progress(id, L.t("Разрешение на USB для загрузчика", "USB access for the loader"), 0);
            perm(loader);
            try (Flasher fl = Flasher.open(um, loader)) {
                fl.flash(ota, o.optBoolean("force"), (step, done) -> progress(id, step, done));
            }
            progress(id, L.t("Пульт перезагружается", "The controller is restarting"), 1);
            waitUsb(Flasher.PID_ANDROID, 10000);
            reply(id, new JSONObject().put("done", true).put("fw", fwState()));
        } catch (Flasher.Mismatch m) {
            try { reply(id, new JSONObject().put("mismatch", true).put("same", m.same).put("total", m.total)); }
            catch (Exception ignored) {}
        } catch (Exception e) { reply(id, err(e)); }
    }

    JSONObject usbState() throws Exception {
        UsbDevice d = gcm.find();
        return new JSONObject().put("gcm", d != null)
                .put("perm", d != null && getSystemService(UsbManager.class).hasPermission(d))
                .put("open", gcm.conn != null);
    }

    final class Bridge {
        @JavascriptInterface
        public void lang(String l) { L.ru = "ru".equals(l); }

        @JavascriptInterface
        public String state() {
            try {
                return new JSONObject().put("pads", pads()).put("usb", usbState()).put("fw", fwState())
                        .put("sensor", new JSONObject().put("name", meter.sensorName()).put("hz", meter.maxHz()))
                        .put("fwCached", Firmware.cached(Main.this).exists()).toString();
            } catch (Exception e) { return err(e); }
        }

        @JavascriptInterface
        public String asset(String path) {
            try (InputStream in = getAssets().open(path)) { return new String(Firmware.readAll(in), "UTF-8"); }
            catch (Exception e) { return null; }
        }

        /**
         * spec: {"m0":{"amp":..,"ms":..},"m1":{..},"ms":total}; replies a trial with "via": "android" (the pad's
         * vibrators, as games use them: DualSense / Xbox mode) or "fw" (firmware test pulse, Android mode).
         */
        @JavascriptInterface
        public void measure(String id, String spec) {
            abort = false;
            work.post(() -> {
                try {
                    JSONObject o = new JSONObject(spec);
                    VibratorManager vm = rumblePad();
                    JSONObject r;
                    if (vm != null) {
                        VibrationEffect e0 = Meter.effect(o.optJSONObject("m0")), e1 = Meter.effect(o.optJSONObject("m1"));
                        r = meter.trial(() -> Meter.play(vm, e0, e1), o.getLong("ms"), o, () -> abort).put("via", "android");
                    } else {
                        UsbDevice d = gcm.find();
                        if (d == null) throw new IllegalStateException(L.t("нет геймпада с вибрацией", "no controller with rumble"));
                        gcm.open(d);
                        JSONObject m0 = o.optJSONObject("m0"), m1 = o.optJSONObject("m1");
                        int a0 = m0 == null ? 0 : m0.optInt("amp"), a1 = m1 == null ? 0 : m1.optInt("amp");
                        long ms = Gcm.units(o.getLong("ms")) * 250L; // the firmware counts in 250 ms steps
                        r = meter.trial(() -> gcm.motor(a0, ms, a1, ms), ms, o, () -> abort).put("via", "fw").put("ms", ms);
                    }
                    reply(id, r);
                } catch (InterruptedException ie) {
                    reply(id, "{\"error\":\"" + L.t("прервано", "cancelled") + "\"}");
                } catch (Exception e) {
                    reply(id, err(e));
                }
            });
        }

        @JavascriptInterface
        public void cancel() {
            abort = true;
            VibratorManager vm = rumblePad();
            if (vm != null) vm.cancel();
            else work.post(() -> { try { if (gcm.conn != null) gcm.motor(0, 250, 0, 250); } catch (Exception ignored) {} });
        }

        @JavascriptInterface
        public void gcmConnect(String id) { work.post(() -> connect(id)); }

        /** Rumble config from the pad: {"s0","k0","s1","k1"} (strength %, trigger-rumble flag). */
        @JavascriptInterface
        public void gcmGet(String id) {
            work.post(() -> {
                try {
                    int[] v = gcm.rumble();
                    reply(id, new JSONObject().put("s0", v[0]).put("k0", v[1]).put("s1", v[2]).put("k1", v[3]));
                } catch (Exception e) { reply(id, err(e)); }
            });
        }

        /** json: {"level" 25/50/75/100, "min0","max0","min1","max1" 0-255}. */
        @JavascriptInterface
        public void gcmSet(String id, String json) {
            work.post(() -> {
                try {
                    JSONObject o = new JSONObject(json);
                    int level = o.getInt("level");
                    if (level != 25 && level != 50 && level != 75 && level != 100) throw new IllegalArgumentException(L.t("сила 25/50/75/100", "strength 25/50/75/100"));
                    gcm.setRumble(level, o.getInt("min0"), o.getInt("max0"), o.getInt("min1"), o.getInt("max1"));
                    reply(id, "{\"ok\":true}");
                } catch (Exception e) { reply(id, err(e)); }
            });
        }

        @JavascriptInterface
        public void fwDownload(String id) {
            work.post(() -> {
                try {
                    long[] last = {0};
                    Firmware.download(Main.this, (done, total) -> {
                        long now = System.currentTimeMillis();
                        if (now - last[0] < 150) return;
                        last[0] = now;
                        reply(id, "{\"progress\":" + done + ",\"total\":" + total + "}");
                    });
                    reply(id, "{\"done\":true}");
                } catch (Exception e) { reply(id, err(e)); }
            });
        }

        /** json: {"version":9513,"edits":[["220c8","5944..."],..]}; replies {"path":..}. */
        @JavascriptInterface
        public void fwBuild(String id, String json) {
            work.post(() -> {
                try {
                    JSONObject o = new JSONObject(json);
                    List<int[]> offs = new ArrayList<>();
                    List<byte[]> data = new ArrayList<>();
                    edits(o.getJSONArray("edits"), offs, data);
                    String path = Firmware.buildAndSave(Main.this, o.getInt("version"), offs, data);
                    reply(id, new JSONObject().put("path", path));
                } catch (Exception e) { reply(id, err(e)); }
            });
        }

        /** json: {"edits":[..], "force":bool}: see flash(). */
        @JavascriptInterface
        public void fwFlash(String id, String json) {
            work.post(() -> {
                try { flash(id, new JSONObject(json)); } catch (Exception e) { reply(id, err(e)); }
            });
        }

        @JavascriptInterface
        public void exit() { finishAndRemoveTask(); }

    }
}
