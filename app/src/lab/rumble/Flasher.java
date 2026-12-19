package lab.rumble;

import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import java.io.Closeable;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * Firmware update over USB, done the way GameSir's app does it for this pad (its libJieLiUsbOta.so, class
 * JL_Bootloader). In Android mode the vendor channel takes "03 01" and the pad comes back as the JieLi loader
 * 3537:2001: a HID device with 64-byte interrupt reports.
 * Loader packet: AA 55, u16 length (payload + 2), command, 0, payload, CRC16-XMODEM of all bytes before it (LE);
 * the bytes from the command on are XORed with 4E 61 BC 00. Replies: same frame, command, status (0 = ok), data.
 * Update: zone "app_dir_head" tells where the update starts in ota.bin, where it goes in flash and the block size;
 * blocks whose CRC already matches are skipped, block 0 is erased first and written last, then all CRCs are checked.
 */
class Flasher implements Closeable {
    static final int VID = 0x3537, PID_ANDROID = 0x0112, PID_LOADER = 0x2001;
    static final byte[] KEY = {0x4E, 0x61, (byte) 0xBC, 0x00};
    static final int INIT = 0xC0, ERASE = 0xC2, WRITE = 0xC3, CRC = 0xC4, REBOOT = 0xCA;

    interface Progress { void at(String step, float done); }

    /** Fewer than half of the pad's blocks match the new image: nothing was erased, the pad was sent back. */
    static final class Mismatch extends IOException {
        final int same, total;
        Mismatch(int same, int total) {
            super(L.t("в пульте совпало " + same + " из " + total + " блоков", same + " of " + total + " blocks match"));
            this.same = same;
            this.total = total;
        }
    }

    final UsbDeviceConnection conn;
    final UsbInterface intf;
    final UsbEndpoint in, out;

    Flasher(UsbDeviceConnection conn, UsbInterface intf, UsbEndpoint in, UsbEndpoint out) {
        this.conn = conn;
        this.intf = intf;
        this.in = in;
        this.out = out;
    }

    static UsbDevice find(UsbManager um, int pid) {
        for (UsbDevice d : um.getDeviceList().values())
            if (d.getVendorId() == VID && d.getProductId() == pid) return d;
        return null;
    }

    /** The loader's first HID interface with an interrupt IN and OUT endpoint (needs USB permission). */
    static Flasher open(UsbManager um, UsbDevice d) throws IOException {
        for (int i = 0; i < d.getInterfaceCount(); i++) {
            UsbInterface f = d.getInterface(i);
            if (f.getInterfaceClass() != UsbConstants.USB_CLASS_HID) continue;
            UsbEndpoint in = null, out = null;
            for (int e = 0; e < f.getEndpointCount(); e++) {
                UsbEndpoint ep = f.getEndpoint(e);
                if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_INT) continue;
                if (ep.getDirection() == UsbConstants.USB_DIR_IN) in = ep; else out = ep;
            }
            if (in == null || out == null) continue;
            UsbDeviceConnection c = um.openDevice(d);
            if (c == null) throw new IOException(L.t("не удалось открыть загрузчик пульта", "could not open the controller's loader"));
            if (!c.claimInterface(f, true)) { c.close(); throw new IOException(L.t("загрузчик пульта занят", "the controller's loader is busy")); }
            return new Flasher(c, f, in, out);
        }
        throw new IOException(L.t("у загрузчика нет HID-интерфейса", "the loader has no HID interface"));
    }

    @Override
    public void close() {
        conn.releaseInterface(intf);
        conn.close();
    }

    static byte[] packet(int cmd, byte[] payload) {
        int n = payload.length;
        byte[] p = new byte[64];
        p[0] = (byte) 0xAA;
        p[1] = 0x55;
        p[2] = (byte) (n + 2);
        p[3] = (byte) ((n + 2) >> 8);
        p[4] = (byte) cmd;
        System.arraycopy(payload, 0, p, 6, n);
        for (int i = 0; i < n + 2; i++) p[4 + i] ^= KEY[i & 3];
        int crc = Firmware.crc16(p, 0, n + 6);
        p[n + 6] = (byte) crc;
        p[n + 7] = (byte) (crc >> 8);
        return p;
    }

    // the two USB transfers (the desktop test replaces them with a simulated loader)
    boolean send(byte[] p) { return conn.bulkTransfer(out, p, 64, 500) == 64; }

    int recv(byte[] r) { return conn.bulkTransfer(in, r, 64, 3000); }

    /** Sends a command; returns the decrypted reply (r[4] = command, r[5] = status), or null for REBOOT. */
    byte[] cmd(int cmd, byte[] payload) throws IOException {
        byte[] p = packet(cmd, payload);
        if (!send(p)) throw new IOException(L.t("загрузчик не принял команду", "the loader did not take the command"));
        if (cmd == REBOOT) return null;
        byte[] r = new byte[64];
        for (int t = 0; t < 3; t++) {
            if (recv(r) < 64 || zero(r)) continue;
            for (int i = 0; i < 60; i++) r[4 + i] ^= KEY[i & 3];
            if ((r[4] & 0xFF) != cmd)
                throw new IOException(String.format(L.t("загрузчик ответил на %02X командой %02X", "the loader answered %02X with %02X"), cmd, r[4] & 0xFF));
            return r;
        }
        throw new IOException(String.format(L.t("загрузчик не ответил на %02X", "the loader did not answer %02X"), cmd));
    }

    byte[] ok(int cmd, byte[] payload) throws IOException {
        byte[] r = cmd(cmd, payload);
        if (r[5] != 0) throw new IOException(String.format(L.t("загрузчик: команда %02X, ошибка %d", "loader: command %02X, error %d"), cmd, r[5] & 0xFF));
        return r;
    }

    static boolean zero(byte[] b) {
        for (byte x : b) if (x != 0) return false;
        return true;
    }

    static byte[] u32s(int... v) {
        byte[] b = new byte[v.length * 4];
        for (int i = 0; i < b.length; i++) b[i] = (byte) (v[i / 4] >> (8 * (i % 4)));
        return b;
    }

    /** CRC16 of n blocks of the pad's flash, 16 blocks per command. */
    int[] crcs(int addr, int n, int block) throws IOException {
        int[] c = new int[n];
        for (int i = 0; i < n; i += 16) {
            int k = Math.min(16, n - i);
            byte[] r = ok(CRC, u32s(addr + i * block, k * block, block));
            for (int j = 0; j < k; j++) c[i + j] = Firmware.u16(r, 6 + 2 * j);
        }
        return c;
    }

    void erase(int addr, int size) throws IOException {
        if (size == 256) { ok(ERASE, u32s(addr, 1)); return; }
        for (int a = addr; a < addr + size; a += 4096) ok(ERASE, u32s(a, 2)); // 2 = 4 KB sector
    }

    void write(byte[] img, int from, int addr, int size) throws IOException {
        for (int o = 0; o < size; o += 41) { // 6 + 8 + 41 + 2 bytes fill the 64-byte report
            int k = Math.min(41, size - o);
            byte[] pl = Arrays.copyOf(u32s(addr + o, k), 8 + k);
            System.arraycopy(img, from + o, pl, 8, k);
            ok(WRITE, pl);
        }
    }

    /**
     * Writes ota.bin. Unless force, refuses (after sending the pad back to its firmware) when fewer than half of the
     * pad's blocks already match: then it is another firmware family or another device, and nothing is erased.
     */
    void flash(byte[] ota, boolean force, Progress p) throws IOException, InterruptedException {
        byte[] name = Arrays.copyOf("app_dir_head".getBytes(StandardCharsets.US_ASCII), 17); // char[16] + 0
        byte[] r = null;
        for (int t = 0; t < 5; t++) {
            if (t > 0) Thread.sleep(200);
            r = cmd(INIT, name);
            if (r[5] == 0) break;
        }
        if (r[5] != 0) throw new IOException(L.t("загрузчик не открыл зону прошивки (код ", "the loader did not open the firmware zone (code ") + (r[5] & 0xFF) + ")");
        int from = Firmware.u32(r, 6), addr = Firmware.u32(r, 14), block = Firmware.u32(r, 18);
        String zone = String.format(L.t("файл с 0x%X, флеш 0x%X, блок %d", "file from 0x%X, flash 0x%X, block %d"), from, addr, block);
        if (from < 0 || from >= ota.length || (block != 256 && (block <= 0 || block % 4096 != 0))) {
            cmd(REBOOT, new byte[0]);
            throw new IOException(L.t("загрузчик дал непонятную зону: ", "the loader gave an unexpected zone: ") + zone);
        }
        int n = (ota.length - from + block - 1) / block;
        byte[] img = Arrays.copyOfRange(ota, from, from + n * block);
        Arrays.fill(img, ota.length - from, img.length, (byte) 0xFF);
        int[] want = new int[n];
        for (int i = 0; i < n; i++) want[i] = Firmware.crc16(img, i * block, (i + 1) * block);
        int[] have = crcs(addr, n, block);
        int same = 0;
        for (int i = 0; i < n; i++) if (have[i] == want[i]) same++;
        p.at(zone + L.t(", совпало " + same + " из " + n, ", " + same + " of " + n + " match"), 0);
        if (same == n) { cmd(REBOOT, new byte[0]); return; }
        if (!force && same * 2 < n) { cmd(REBOOT, new byte[0]); throw new Mismatch(same, n); }

        erase(addr, block); // block 0 first: until it is written back last, the pad stays in the loader
        for (int i = 1; i < n; i++) {
            if (have[i] != want[i]) {
                erase(addr + i * block, block);
                write(img, i * block, addr + i * block, block);
            }
            p.at(L.t("Записываю", "Writing"), (float) i / n);
        }
        write(img, 0, addr, block);
        p.at(L.t("Проверяю", "Verifying"), 1);
        if (!Arrays.equals(crcs(addr, n, block), want))
            throw new IOException(L.t("после записи CRC не сошёлся: пульт остался в режиме прошивки, прошей ещё раз", "CRC mismatch after writing: the controller stayed in its loader, flash it again"));
        cmd(REBOOT, new byte[0]);
    }
}
