package lab.rumble;

import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.CombinedVibration;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Process;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.VibratorManager;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

// Plays rumble on the pad and measures it with the phone's accelerometer (the phone sits in the pad).
final class Meter implements SensorEventListener {
    static final int CAP = 1 << 20, M = CAP - 1; // sample ring, ~35 min at 500 Hz
    static final long WIN = 20_000_000L;          // 20 ms envelope windows

    final long[] ts = new long[CAP];
    final float[] ax = new float[CAP], ay = new float[CAP], az = new float[CAP];
    volatile int n; // written only by the sensor thread
    final SensorManager sm;
    final Sensor acc;
    final Handler sensorH;

    Meter(SensorManager sm) {
        this.sm = sm;
        acc = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        HandlerThread st = new HandlerThread("sensor", Process.THREAD_PRIORITY_URGENT_DISPLAY);
        st.start();
        sensorH = new Handler(st.getLooper());
    }

    void start() { if (acc != null) sm.registerListener(this, acc, 0, sensorH); }

    void stop() { sm.unregisterListener(this); }

    double maxHz() { return acc == null || acc.getMinDelay() <= 0 ? 0 : 1e6 / acc.getMinDelay(); }

    String sensorName() { return acc == null ? null : acc.getName(); }

    @Override
    public void onSensorChanged(SensorEvent e) {
        int i = n & M;
        ts[i] = e.timestamp;
        ax[i] = e.values[0];
        ay[i] = e.values[1];
        az[i] = e.values[2];
        n = n + 1;
    }

    @Override
    public void onAccuracyChanged(Sensor s, int a) {}

    /** Effect for one motor from a spec: {"amp":a,"ms":t} or {"timings":[..],"amps":[..]}; null if the motor is off. */
    static VibrationEffect effect(JSONObject m) throws JSONException {
        if (m == null) return null;
        if (m.has("timings")) {
            JSONArray t = m.getJSONArray("timings"), a = m.getJSONArray("amps");
            long[] tt = new long[t.length()];
            int[] aa = new int[a.length()];
            for (int i = 0; i < tt.length; i++) tt[i] = t.getLong(i);
            for (int i = 0; i < aa.length; i++) aa[i] = Math.max(0, Math.min(255, a.getInt(i)));
            return VibrationEffect.createWaveform(tt, aa, -1);
        }
        int amp = m.optInt("amp", 0);
        return amp <= 0 ? null : VibrationEffect.createOneShot(m.getLong("ms"), Math.min(255, amp));
    }

    static void play(VibratorManager vm, VibrationEffect e0, VibrationEffect e1) {
        int[] ids = vm.getVibratorIds();
        CombinedVibration.ParallelCombination c = CombinedVibration.startParallel();
        boolean any = false;
        for (int id : ids) {
            if (id == 0 && e0 != null) { c.addVibrator(0, e0); any = true; }
            if (id == 1 && e1 != null) { c.addVibrator(1, e1); any = true; }
        }
        if (any) vm.vibrate(c.combine());
    }

    interface Play { void run() throws Exception; }

    /**
     * One measured trial: waits, records 300 ms of baseline, runs play, records ms + tail.
     * Returns {"env":[..] 20 ms windows from -300 ms, "cmd":index of the command window, metrics...}.
     */
    JSONObject trial(Play play, long ms, JSONObject spec, java.util.function.BooleanSupplier aborted)
            throws Exception {
        Thread.sleep(spec.optLong("settle", 600)); // let the previous vibration die out
        int i0 = n;
        Thread.sleep(300); // baseline noise
        long tCmd = SystemClock.elapsedRealtimeNanos();
        play.run();
        Thread.sleep(ms + spec.optLong("tail", 1000));
        if (aborted.getAsBoolean()) throw new InterruptedException();
        return analyze(i0, n, tCmd, ms);
    }

    // Envelope = RMS of per-axis sample-to-sample differences in 20 ms windows (drops gravity and hand drift).
    JSONObject analyze(int i0, int i1, long tCmd, long ms) throws JSONException {
        JSONObject r = new JSONObject();
        int cnt = i1 - i0;
        if (cnt < 50 || cnt > CAP) return r.put("error", L.t("мало данных с акселерометра (", "too little accelerometer data (") + cnt + ")");
        long t0 = ts[i0 & M], tl = ts[(i1 - 1) & M];
        int nw = (int) ((tl - t0) / WIN) + 1;
        double[] s = new double[nw];
        int[] k = new int[nw];
        for (int j = i0 + 1; j < i1; j++) {
            int a = j & M, p = (j - 1) & M;
            double dx = ax[a] - ax[p], dy = ay[a] - ay[p], dz = az[a] - az[p];
            int w = (int) ((ts[a] - t0) / WIN);
            s[w] += dx * dx + dy * dy + dz * dz;
            k[w]++;
        }
        double[] env = new double[nw];
        for (int w = 0; w < nw; w++) env[w] = k[w] > 0 ? Math.sqrt(s[w] / k[w]) : 0;
        int wc = (int) Math.max(1, Math.min(nw, (tCmd - t0) / WIN));
        double mean = 0, sd = 0;
        int nb = 0;
        for (int w = 0; w < wc; w++) if (k[w] > 0) { mean += env[w]; nb++; }
        mean /= Math.max(1, nb);
        for (int w = 0; w < wc; w++) if (k[w] > 0) sd += (env[w] - mean) * (env[w] - mean);
        sd = Math.sqrt(sd / Math.max(1, nb));
        double thr = Math.max(mean + 6 * sd, mean * 2.5);
        int on = -1, off = -1, gap = 0;
        for (int w = wc; w < nw; w++) {
            if (env[w] > thr) {
                if (on < 0) on = w;
                off = w;
                gap = 0;
            } else if (on >= 0 && ++gap > 3) break; // allow 60 ms dips
        }
        JSONArray ea = new JSONArray();
        for (double v : env) ea.put(Math.round(v * 1000) / 1000.0);
        r.put("env", ea).put("cmd", wc).put("win", 20).put("noise", mean)
                .put("hz", (cnt - 1) / ((tl - t0) / 1e9));
        if (on >= 0) {
            double[] v = java.util.Arrays.copyOfRange(env, on, off + 1);
            double peak = 0;
            for (double x : v) peak = Math.max(peak, x);
            java.util.Arrays.sort(v);
            r.put("on", true).put("latency", (on - wc) * 20).put("duration", (off - on + 1) * 20)
                    .put("level", v[v.length / 2]).put("peak", peak);
        } else r.put("on", false);
        double st = 0;
        int ns = 0;
        if (ms >= 1000) for (int w = wc + 30; w < Math.min(nw, wc + ms / 20); w++) if (k[w] > 0) { st += env[w]; ns++; }
        if (ns > 0) r.put("steady", st / ns)
                .put("freq", peakHz(i0, i1, t0 + (wc + 30) * WIN, t0 + Math.min(nw, wc + ms / 20) * WIN));
        return r;
    }

    // Strongest vibration frequency (~ motor speed) in [ta, tb): DFT 20..240 Hz on sample timestamps.
    // Above half the sample rate (~240 Hz) a faster motor folds back and reads lower.
    double peakHz(int i0, int i1, long ta, long tb) {
        int j0 = i0, j1 = i1;
        while (j0 < i1 && ts[j0 & M] < ta) j0++;
        while (j1 > j0 && ts[(j1 - 1) & M] >= tb) j1--;
        if (j1 - j0 < 100) return 0;
        double best = 0, bf = 0;
        for (float[] a : new float[][] {ax, ay, az}) {
            double mean = 0;
            for (int j = j0; j < j1; j++) mean += a[j & M];
            mean /= j1 - j0;
            for (int f = 20; f <= 240; f++) {
                double re = 0, im = 0, w = 2 * Math.PI * f / 1e9;
                for (int j = j0; j < j1; j++) {
                    double x = a[j & M] - mean, ph = w * (ts[j & M] - ta);
                    re += x * Math.cos(ph);
                    im += x * Math.sin(ph);
                }
                double pw = re * re + im * im;
                if (pw > best) { best = pw; bf = f; }
            }
        }
        return bf;
    }
}
