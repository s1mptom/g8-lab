package lab.rumble;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

// Desktop self-check: the on-phone builder must give the same ota.bin as tools/build_fw.py.
// usage (from the project root): sh app/test/check.sh
public class FirmwareCheck {
    public static void main(String[] a) throws Exception {
        byte[] ota = Files.readAllBytes(Path.of("firmware/9011/ota.bin"));
        List<byte[]> data = new ArrayList<>();
        List<int[]> offs = edits("patches/edits_9011_raw.txt", data);
        String sha = Firmware.sha256(Firmware.patch(ota, offs, data));
        if (!sha.equals("4791064ffeec616701a2439b0ec6601276c7e858ee2420bb137045bea11c0ff3"))
            throw new AssertionError("9512 mismatch: " + sha);
        // 9515: same bytes as tools/build_fw.py made (build/9515, from patches/edits_9515.txt)
        data = new ArrayList<>();
        offs = edits("patches/edits_9515.txt", data);
        byte[] py;
        try (var z = new java.util.zip.ZipFile("build/9515/G8-Plus-MFi-firmware-9515.zip")) {
            py = z.getInputStream(z.getEntry("ota.bin")).readAllBytes();
        }
        if (!java.util.Arrays.equals(Firmware.patch(ota, offs, data), py)) throw new AssertionError("9515 differs from build_fw.py");
        offs.add(new int[]{offs.get(0)[0] + 4});
        data.add(new byte[]{1});
        try { Firmware.patch(ota, offs, data); throw new AssertionError("overlap not caught"); }
        catch (java.io.IOException expected) {}
        System.out.println("ok: on-phone build == build_fw.py (9512, 9515)");
    }

    /** Edit file -> offsets; the bytes are added to out. */
    static List<int[]> edits(String path, List<byte[]> out) throws Exception {
        List<int[]> offs = new ArrayList<>();
        for (String line : Files.readAllLines(Path.of(path))) {
            line = line.split("#")[0].trim();
            if (line.isEmpty()) continue;
            String[] p = line.split(":");
            byte[] b = new byte[p[1].length() / 2];
            for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(p[1].substring(2 * i, 2 * i + 2), 16);
            offs.add(new int[]{Integer.parseInt(p[0], 16)});
            out.add(b);
        }
        return offs;
    }
}
