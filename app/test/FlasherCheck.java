package lab.rumble;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Random;

// Desktop check of Flasher against a simulated JieLi loader (the protocol as read from GameSir's
// libJieLiUsbOta.so). It checks our flash logic, not the real loader: that only the pad can.
// usage (from the project root): sh app/test/check.sh
public class FlasherCheck {
    /** NOR flash behind the loader's commands; replies in the same frame as the requests. */
    static class Sim extends Flasher {
        final byte[] mem = new byte[0x60000];
        final int from, addr, block;
        byte[] reply;
        int erases, writes;
        boolean rebooted;

        Sim(int from, int addr, int block) {
            super(null, null, null, null);
            this.from = from;
            this.addr = addr;
            this.block = block;
            Arrays.fill(mem, (byte) 0xFF);
        }

        void load(byte[] ota) {
            System.arraycopy(ota, from, mem, addr, ota.length - from);
        }

        @Override
        boolean send(byte[] p) {
            check(p[0] == (byte) 0xAA && p[1] == 0x55, "frame");
            int len = Firmware.u16(p, 2), n = len - 2;
            check(Firmware.crc16(p, 0, n + 6) == Firmware.u16(p, n + 6), "crc");
            byte[] d = p.clone();
            for (int i = 0; i < len; i++) d[4 + i] ^= KEY[i & 3];
            int cmd = d[4] & 0xFF;
            check(d[5] == 0, "byte 5");
            byte[] out = new byte[60];
            switch (cmd) {
                case INIT:
                    check(new String(d, 6, 12).equals("app_dir_head") && n == 17, "init payload");
                    put(out, 2, from, 0x40000, addr, block);
                    break;
                case CRC: {
                    int a = Firmware.u32(d, 6), size = Firmware.u32(d, 10), b = Firmware.u32(d, 14);
                    check(b == block && size / b <= 16 && size % b == 0, "crc args");
                    for (int i = 0; i < size / b; i++) {
                        int c = Firmware.crc16(mem, a + i * b, a + (i + 1) * b);
                        out[2 + 2 * i] = (byte) c;
                        out[3 + 2 * i] = (byte) (c >> 8);
                    }
                    break;
                }
                case ERASE: {
                    int a = Firmware.u32(d, 6), mode = Firmware.u32(d, 10), size = mode == 1 ? 256 : mode == 2 ? 4096 : -1;
                    check(size > 0 && a % size == 0, "erase args");
                    Arrays.fill(mem, a, a + size, (byte) 0xFF);
                    erases++;
                    break;
                }
                case WRITE: {
                    int a = Firmware.u32(d, 6), k = Firmware.u32(d, 10);
                    check(k <= 41 && n == 8 + k, "write args");
                    for (int i = 0; i < k; i++) {
                        check(mem[a + i] == (byte) 0xFF, "write to unerased flash at " + Integer.toHexString(a + i));
                        mem[a + i] = d[14 + i];
                    }
                    writes++;
                    break;
                }
                case REBOOT:
                    rebooted = true;
                    return true;
                default:
                    throw new AssertionError("command " + cmd);
            }
            out[0] = (byte) cmd; // status out[1] = 0
            byte[] r = new byte[64];
            r[0] = (byte) 0xAA;
            r[1] = 0x55;
            r[2] = 58;
            for (int i = 0; i < 60; i++) r[4 + i] = (byte) (out[i] ^ KEY[i & 3]);
            reply = r;
            return true;
        }

        @Override
        int recv(byte[] r) {
            if (reply == null) return -1;
            System.arraycopy(reply, 0, r, 0, 64);
            reply = null;
            return 64;
        }

        static void put(byte[] out, int at, int... v) {
            for (int i = 0; i < v.length * 4; i++) out[at + i] = (byte) (v[i / 4] >> (8 * (i % 4)));
        }
    }

    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }

    static byte[] build(byte[] ota, String edits) throws Exception {
        List<int[]> offs = new ArrayList<>();
        List<byte[]> data = new ArrayList<>();
        for (String line : Files.readAllLines(Path.of(edits))) {
            line = line.split("#")[0].trim();
            if (line.isEmpty()) continue;
            String[] p = line.split(":");
            byte[] b = new byte[p[1].length() / 2];
            for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(p[1].substring(2 * i, 2 * i + 2), 16);
            offs.add(new int[]{Integer.parseInt(p[0], 16)});
            data.add(b);
        }
        return Firmware.patch(ota, offs, data);
    }

    static void expectImage(Sim s, byte[] ota) {
        for (int i = s.from; i < ota.length; i++)
            check(s.mem[s.addr + i - s.from] == ota[i], "flash differs at file offset " + Integer.toHexString(i));
        int end = s.addr + ota.length - s.from, pad = (end + s.block - 1) / s.block * s.block;
        for (int a = end; a < pad; a++) check(s.mem[a] == (byte) 0xFF, "padding");
    }

    public static void main(String[] a) throws Exception {
        byte[] stock = Files.readAllBytes(Path.of("firmware/9011/ota.bin"));
        byte[] v9512 = build(stock, "patches/edits_9011_raw.txt"), v9514 = build(stock, "patches/edits_9514.txt");
        Flasher.Progress quiet = (step, done) -> {};
        for (int[] cfg : new int[][]{{0, 0x1000, 4096}, {0x5000, 0x2000, 256}}) {
            // 9512 -> 9514: only the changed blocks are written, block 0 last; CRCs checked; reboot
            Sim s = new Sim(cfg[0], cfg[1], cfg[2]);
            s.load(v9512);
            s.flash(v9514, false, quiet);
            expectImage(s, v9514);
            check(s.rebooted, "reboot");
            int blocks = (v9514.length - s.from + s.block - 1) / s.block;
            check(s.erases < blocks / 2, "erased " + s.erases + " of " + blocks + " blocks");

            // another firmware in the pad: refused before any erase, pad sent back
            s = new Sim(cfg[0], cfg[1], cfg[2]);
            byte[] other = v9512.clone();
            new Random(1).nextBytes(other);
            s.load(other);
            try { s.flash(v9514, false, quiet); throw new AssertionError("mismatch not caught"); }
            catch (Flasher.Mismatch m) { check(s.erases == 0 && s.writes == 0 && s.rebooted, "mismatch: untouched"); }
            s.rebooted = false;
            s.flash(v9514, true, quiet); // forced: writes everything
            expectImage(s, v9514);

            // already there: nothing written
            s = new Sim(cfg[0], cfg[1], cfg[2]);
            s.load(v9514);
            s.flash(v9514, false, quiet);
            check(s.erases == 0 && s.writes == 0 && s.rebooted, "same image: untouched");
        }
        System.out.println("ok: Flasher vs simulated loader (9512 -> 9514, other firmware, same firmware)");
    }
}
