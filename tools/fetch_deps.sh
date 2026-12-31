#!/bin/sh
# Fetch third-party tools and the official firmware into the gitignored folders.
set -e
cd "$(dirname "$0")/.."
[ -d third_party/pi32v2-isa ] || git clone --depth 1 https://github.com/jvitkauskas/pi32v2-isa third_party/pi32v2-isa  # MIT-0
if [ ! -f third_party/controller-mod-tool/mfifw.py ]; then  # jun182, MIT
  git clone --depth 1 https://github.com/jun182/controller-mod-tool third_party/cmt-src
  mkdir -p third_party/controller-mod-tool
  cp third_party/cmt-src/mfi/mfifw.py third_party/controller-mod-tool/ 2>/dev/null || find third_party/cmt-src -name mfifw.py -exec cp {} third_party/controller-mod-tool/ \;
fi
for v in 8900 9011; do
  mkdir -p firmware/$v
  z=firmware/$v/G8-Plus-MFi-firmware-$v.zip
  [ -f "$z" ] || curl -fL -o "$z" "https://ota.xiaoji.com/download/G8-Plus-MFi-firmware-$v.zip"
  (cd firmware/$v && unzip -o -q "G8-Plus-MFi-firmware-$v.zip")
  python3 -I tools/g8mfi.py firmware/$v/ota.bin firmware/$v/area.bin  # decrypted program area (tools/mk9515.py)
done
echo done
