package lab.rumble;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.provider.MediaStore;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

// Builds a patched G8+ MFi firmware zip from GameSir's official image, on the phone.
// Port of jun182/controller-mod-tool mfifw.py (MIT): SFC decrypt/encrypt, CRC16-XMODEM entries, build checks.
final class Firmware {
    static final String OFFICIAL_URL = "https://ota.xiaoji.com/download/G8-Plus-MFi-firmware-9011.zip";
    static final String OTA_SHA256 = "ff1bbc176c348eeb08f54bf3af76a7d4c92c2bb8c68877694b1fdb99818bd9b3";
    static final int POLY = 0x1021, KEY = 0x3496, BLK = 32, AREA = 0x5000;

    interface Progress { void at(long done, long total); }

    static File cached(Context c) { return new File(c.getFilesDir(), "G8-Plus-MFi-firmware-9011.zip"); }

    /** Downloads GameSir's official 9011 zip once and checks it is the expected image. */
    static void download(Context c, Progress p) throws IOException {
        File out = cached(c), tmp = new File(c.getFilesDir(), "download.tmp");
        HttpURLConnection h = (HttpURLConnection) new URL(OFFICIAL_URL).openConnection();
        h.setConnectTimeout(15000);
        h.setReadTimeout(30000);
        if (h.getResponseCode() != 200) throw new IOException(L.t("сервер GameSir ответил ", "GameSir's server answered ") + h.getResponseCode());
        long total = h.getContentLengthLong(), done = 0;
        try (InputStream in = h.getInputStream(); OutputStream o = new FileOutputStream(tmp)) {
            byte[] buf = new byte[16384];
            for (int r; (r = in.read(buf)) > 0; ) { o.write(buf, 0, r); done += r; p.at(done, total); }
        } finally { h.disconnect(); }
        unzip(tmp, "ota.bin"); // throws if the zip is not the expected official image
        if (!tmp.renameTo(out)) throw new IOException(L.t("не удалось сохранить файл", "could not save the file"));
    }

    static byte[] unzip(File zip, String name) throws IOException {
        try (ZipInputStream z = new ZipInputStream(new FileInputStream(zip))) {
            for (ZipEntry e; (e = z.getNextEntry()) != null; ) {
                if (!e.getName().equals(name)) continue;
                byte[] b = readAll(z);
                if (name.equals("ota.bin") && !sha256(b).equals(OTA_SHA256))
                    throw new IOException(L.t("это не официальная прошивка 9011", "this is not the official 9011 firmware"));
                return b;
            }
        }
        throw new IOException(L.t("в архиве нет ", "the archive has no ") + name);
    }

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        for (int r; (r = in.read(buf)) > 0; ) o.write(buf, 0, r);
        return o.toByteArray();
    }

    static String sha256(byte[] b) {
        try {
            StringBuilder s = new StringBuilder();
            for (byte x : MessageDigest.getInstance("SHA-256").digest(b)) s.append(String.format("%02x", x & 0xFF));
            return s.toString();
        } catch (Exception e) { throw new RuntimeException(e); }
    }

    static void crypt(byte[] a, int off, int len) {
        for (int o = 0; o < len; o += BLK) {
            int s = (KEY ^ (o >> 2)) & 0xFFFF;
            for (int i = o; i < Math.min(o + BLK, len); i++) {
                a[off + i] ^= (byte) s;
                s = ((s << 1) & 0xFFFF) ^ ((s & 0x8000) != 0 ? POLY : 0);
            }
        }
    }

    static int crc16(byte[] b, int lo, int hi) {
        int c = 0;
        for (int i = lo; i < hi; i++) {
            c ^= (b[i] & 0xFF) << 8;
            for (int k = 0; k < 8; k++) c = (c & 0x8000) != 0 ? ((c << 1) ^ POLY) & 0xFFFF : (c << 1) & 0xFFFF;
        }
        return c;
    }

    static int u16(byte[] a, int o) { return (a[o] & 0xFF) | (a[o + 1] & 0xFF) << 8; }

    static int u32(byte[] a, int o) { return u16(a, o) | u16(a, o + 2) << 16; }

    static void put16(byte[] a, int o, int v) { a[o] = (byte) v; a[o + 1] = (byte) (v >> 8); }

    /** Data range of entry i: app_area_head covers 0x20..len, the others addr..addr+len. */
    static int[] range(byte[] a, int i) {
        int addr = u32(a, i * 32 + 4), len = u32(a, i * 32 + 8);
        return i == 0 ? new int[]{0x20, len} : new int[]{addr, addr + len};
    }

    static boolean crcOk(byte[] a) {
        for (int i = 0; i < 3; i++) {
            int[] r = range(a, i);
            if (r[0] < 0 || r[1] > a.length || r[0] > r[1]) return false;
            if (u16(a, i * 32) != crc16(a, i * 32 + 2, (i + 1) * 32) || u16(a, i * 32 + 2) != crc16(a, r[0], r[1]))
                return false;
        }
        return true;
    }

    static byte[] decode(byte[] ota) throws IOException {
        if (ota.length < AREA + 96 || ota[4] != 'G' || ota[5] != '8' || ota[6] != 'M' || ota[7] != 'F')
            throw new IOException(L.t("это не прошивка G8+ MFi", "this is not G8+ MFi firmware"));
        byte[] a = java.util.Arrays.copyOfRange(ota, AREA, ota.length);
        crypt(a, 0, a.length);
        if (!new String(a, 16, 13, "ISO-8859-1").equals("app_area_head")) throw new IOException(L.t("область не расшифровалась", "the firmware area did not decrypt"));
        return a;
    }

    /** Official ota.bin + edits {area offset, bytes} -> new ota.bin, with mfifw.py's checks. */
    static byte[] patch(byte[] ota, List<int[]> offs, List<byte[]> data) throws IOException {
        if (!sha256(ota).equals(OTA_SHA256)) throw new IOException(L.t("база не официальная 9011", "the base is not the official 9011"));
        byte[] plain = decode(ota), a = plain.clone();
        int[] app = range(a, 1);
        for (int k = 0; k < offs.size(); k++) {
            int off = offs.get(k)[0];
            byte[] b = data.get(k);
            if (off < app[0] || off + b.length > app[1]) throw new IOException(L.t("правка вне app.bin: ", "patch outside app.bin: ") + Integer.toHexString(off));
            for (int j = 0; j < k; j++)
                if (off < offs.get(j)[0] + data.get(j).length && offs.get(j)[0] < off + b.length)
                    throw new IOException(L.t("правки пересекаются: ", "patches overlap: ") + Integer.toHexString(off));
            System.arraycopy(b, 0, a, off, b.length);
        }
        for (int i : new int[]{1, 2, 0}) { // app.bin and cfg first, the area header last (it covers them)
            int[] r = range(a, i);
            put16(a, i * 32 + 2, crc16(a, r[0], r[1]));
            put16(a, i * 32, crc16(a, i * 32 + 2, (i + 1) * 32));
        }
        int end = u32(a, 8);
        byte[] out = ota.clone(), enc = java.util.Arrays.copyOf(a, end);
        crypt(enc, 0, end);
        System.arraycopy(enc, 0, out, AREA, end);
        byte[] back = decode(out);
        if (!java.util.Arrays.equals(back, a) || !crcOk(back)) throw new IOException(L.t("проверка сборки не прошла", "build check failed"));
        for (int i = 0; i < a.length; i++) { // nothing may change outside the edits and the 3 entries' CRC fields
            if (a[i] == plain[i] || (i < 96 && i % 32 < 4)) continue;
            boolean inEdit = false;
            for (int k = 0; k < offs.size() && !inEdit; k++)
                inEdit = i >= offs.get(k)[0] && i < offs.get(k)[0] + data.get(k).length;
            if (!inEdit) throw new IOException(L.t("лишнее изменение по смещению ", "unexpected change at offset ") + Integer.toHexString(i));
        }
        return out;
    }

    /** The official ota.bin (downloaded and checked before) with the edits applied. */
    static byte[] ota(Context c, List<int[]> offs, List<byte[]> data) throws IOException {
        return patch(unzip(cached(c), "ota.bin"), offs, data);
    }

    /** Builds G8-Plus-MFi-firmware-<version>.zip (patched ota.bin + official pd.bin) into Download/GameSir. */
    static String buildAndSave(Context c, int version, List<int[]> offs, List<byte[]> data) throws IOException {
        byte[] ota = ota(c, offs, data), pd = unzip(cached(c), "pd.bin");
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        try (ZipOutputStream z = new ZipOutputStream(bo)) {
            z.putNextEntry(new ZipEntry("ota.bin"));
            z.write(ota);
            z.closeEntry();
            z.putNextEntry(new ZipEntry("pd.bin"));
            z.write(pd);
            z.closeEntry();
        }
        String name = "G8-Plus-MFi-firmware-" + version + ".zip";
        ContentResolver cr = c.getContentResolver();
        ContentValues v = new ContentValues();
        v.put(MediaStore.Downloads.DISPLAY_NAME, name);
        v.put(MediaStore.Downloads.MIME_TYPE, "application/zip");
        v.put(MediaStore.Downloads.RELATIVE_PATH, "Download/GameSir");
        Uri u = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        if (u == null) throw new IOException(L.t("не удалось создать файл в Загрузках", "could not create the file in Downloads"));
        try (OutputStream o = cr.openOutputStream(u)) { o.write(bo.toByteArray()); }
        return "Download/GameSir/" + name;
    }
}
