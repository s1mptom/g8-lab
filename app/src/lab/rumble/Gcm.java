package lab.rumble;

import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import java.io.IOException;

// GameSir's vendor channel ("GCM"): a 64-byte HID interface (usage page 0xFF7A) whose OUT endpoint is 0x03.
// It exists in the pad's Android mode (3537:0112), not in DualSense or Xbox 360 mode.
// Packets: [0] command, [2] length (we always send 64), checksum = sum of bytes 0..62 in byte 63.
final class Gcm {
    static final int VID = 0x3537;
    final UsbManager um;
    UsbDevice dev;
    UsbDeviceConnection conn;
    UsbInterface intf;
    UsbEndpoint out, in;

    Gcm(UsbManager um) { this.um = um; }

    /** The pad in a mode that has the vendor interface, or null. */
    UsbDevice find() {
        for (UsbDevice d : um.getDeviceList().values())
            if (d.getVendorId() == VID && vendorIntf(d) != null) return d;
        return null;
    }

    static UsbInterface vendorIntf(UsbDevice d) {
        for (int i = 0; i < d.getInterfaceCount(); i++) {
            UsbInterface f = d.getInterface(i);
            if (f.getInterfaceClass() != UsbConstants.USB_CLASS_HID) continue;
            for (int e = 0; e < f.getEndpointCount(); e++)
                if (f.getEndpoint(e).getAddress() == 0x03) return f;
        }
        return null;
    }

    synchronized void open(UsbDevice d) throws IOException {
        if (conn != null && d.equals(dev)) return;
        close();
        if (!um.hasPermission(d)) throw new IOException(L.t("нет разрешения на USB", "no USB permission"));
        UsbInterface f = vendorIntf(d);
        UsbDeviceConnection c = um.openDevice(d);
        if (f == null || c == null) throw new IOException(L.t("не удалось открыть геймпад", "could not open the controller"));
        // force: detaches the kernel's hid-generic from this interface only; the gamepad interface keeps working
        if (!c.claimInterface(f, true)) { c.close(); throw new IOException(L.t("интерфейс GameSir занят", "the GameSir interface is busy")); }
        for (int e = 0; e < f.getEndpointCount(); e++) {
            UsbEndpoint ep = f.getEndpoint(e);
            if (ep.getDirection() == UsbConstants.USB_DIR_OUT) out = ep; else in = ep;
        }
        dev = d; conn = c; intf = f;
    }

    synchronized void close() {
        if (conn != null) { conn.releaseInterface(intf); conn.close(); }
        conn = null; dev = null; intf = null; out = in = null;
    }

    static byte[] packet(int... head) {
        byte[] p = new byte[64];
        for (int i = 0; i < head.length; i++) p[i] = (byte) head[i];
        int s = 0;
        for (int i = 0; i < 63; i++) s += p[i] & 0xFF;
        p[63] = (byte) s;
        return p;
    }

    synchronized void send(byte[] p) throws IOException {
        if (conn == null) throw new IOException(L.t("геймпад не открыт", "the controller is not open"));
        if (conn.bulkTransfer(out, p, p.length, 300) != p.length) throw new IOException(L.t("геймпад не принял команду", "the controller did not take the command"));
    }

    /** Sends a command and waits for its echo (the pad answers with a copy of the request, fields filled in). */
    synchronized byte[] ask(byte[] p) throws IOException {
        byte[] r = new byte[64];
        while (in != null && conn != null && conn.bulkTransfer(in, r, 64, 5) > 0) {} // drop stale replies
        send(p);
        long until = System.currentTimeMillis() + 400;
        while (System.currentTimeMillis() < until)
            if (conn.bulkTransfer(in, r, 64, 100) > 0 && r[0] == p[0]) return r;
        throw new IOException(L.t("геймпад не ответил", "the controller did not answer"));
    }

    /** Motor test pulse through the firmware (cmd 0x04): strength 0-255, duration in 250 ms steps. */
    void motor(int a0, long ms0, int a1, long ms1) throws IOException {
        send(new byte[]{4, (byte) a0, (byte) units(ms0), (byte) a1, (byte) units(ms1), 0, 0, 0, 0});
    }

    static int units(long ms) { return (int) Math.max(1, Math.min(255, (ms + 125) / 250)); }

    /** Rumble config (cmd 0x25, read). Returns {strength0 %, key0, strength1 %, key1}. */
    int[] rumble() throws IOException {
        byte[] r = ask(packet(0x25, 1, 64, 0));
        return new int[]{r[4] & 0xFF, r[6] & 0xFF, r[8] & 0xFF, r[10] & 0xFF};
    }

    /**
     * Sets both motors: strength (25/50/75/100 %, the same steps as M + Up/Down) and the output range min..max
     * (fw 9513 keeps it in its saved config; older firmware ignores it). Keeps the trigger-rumble flags.
     */
    void setRumble(int level, int min0, int max0, int min1, int max1) throws IOException {
        int[] cur = rumble();
        send(packet(0x25, 1, 64, 1, level, min0, cur[1], max0, level, min1, cur[3], max1));
    }
}
