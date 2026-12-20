#!/usr/bin/env bash
# Downloads the OCR (Tesseract.js) files the web page needs into vendor/ and lang/.
# They are not stored in git because they are about 12 MB.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
for p in tesseract.js@6.0.1 tesseract.js-core@6.0.0 @tesseract.js-data/eng@1.0.0; do
  (cd "$tmp" && npm pack -q "$p" >/dev/null)
done
mkdir -p vendor lang "$tmp/a" "$tmp/b" "$tmp/c"
tar xzf "$tmp"/tesseract.js-6.0.1.tgz -C "$tmp/a"
tar xzf "$tmp"/tesseract.js-core-6.0.0.tgz -C "$tmp/b"
tar xzf "$tmp"/tesseract.js-data-eng-1.0.0.tgz -C "$tmp/c"
cp "$tmp"/a/package/dist/{tesseract.min.js,worker.min.js} vendor/
cp "$tmp"/b/package/{tesseract-core-lstm.wasm.js,tesseract-core-simd-lstm.wasm.js} vendor/
# The page host can't serve .gz files, so wrap the language data in a script.
python3 - "$tmp"/c/package/4.0.0_best_int/eng.traineddata.gz <<'PY'
import base64, sys
data = base64.b64encode(open(sys.argv[1], "rb").read()).decode()
open("lang/eng-traineddata.js", "w").write('self.ENG_TRAINEDDATA_B64="' + data + '";\n')
PY
rm -rf "$tmp"
echo "Done: vendor/ and lang/ are ready."
