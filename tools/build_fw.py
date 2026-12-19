"""Build a patched G8+ MFi firmware zip for the GameSir phone app ("local file") from an official image.

usage: python3 -I tools/build_fw.py <8900|9011> <version, e.g. 9512> <edits.txt...>
-> build/<version>/G8-Plus-MFi-firmware-<version>.zip (ota.bin, plus the official pd.bin for 9011).
The phone app only installs a version above the installed one.
"""
import hashlib, os, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "third_party", "controller-mod-tool"))
import mfifw  # jun182/controller-mod-tool (MIT): decrypt, CRC fix, build checks

OFFICIAL = {"8900": "3c35f03453e97eedcc0e47bc59423f8c4c27d242e651918114737a98c0774fc5",
            "9011": "ff1bbc176c348eeb08f54bf3af76a7d4c92c2bb8c68877694b1fdb99818bd9b3"}
if len(sys.argv) < 4 or sys.argv[1] not in OFFICIAL or not sys.argv[2].isdigit():
    sys.exit(__doc__)
base, version, edits = sys.argv[1], sys.argv[2], sys.argv[3:]
src = os.path.join(ROOT, "firmware", base)
d = open(os.path.join(src, "ota.bin"), "rb").read()
if hashlib.sha256(d).hexdigest() != OFFICIAL[base]:
    sys.exit(f"firmware/{base}/ota.bin is not the official {base} image")
mfifw.STOCK_SHA256 = OFFICIAL[base]  # mfifw.build only knows 8900; its other checks apply as is
out = mfifw.build(d, mfifw.read_edits(edits))
mfifw.check(mfifw.decode(out))
dst = os.path.join(ROOT, "build", version)
os.makedirs(dst, exist_ok=True)
zpath = os.path.join(dst, f"G8-Plus-MFi-firmware-{version}.zip")
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("ota.bin", out)
    if base == "9011":
        z.write(os.path.join(src, "pd.bin"), "pd.bin")  # official second-MCU firmware, unchanged
print(zpath, "ota.bin sha256", hashlib.sha256(out).hexdigest())
