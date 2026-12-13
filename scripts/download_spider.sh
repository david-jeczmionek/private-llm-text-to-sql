#!/usr/bin/env bash
# Downloads Spider 1.0 (dev split and its databases) and the official Spider evaluation code.
#
#   ./scripts/download_spider.sh        # into ~/data/private-llm-text-to-sql (or $SPIDER_DATA)
#   PYTHON=.venv/bin/python ./scripts/download_spider.sh   # the interpreter that has gdown installed
#
# Spider 1.0 (Yu et al., 2018, CC BY-SA 4.0) comes from the Google Drive link on
# https://yale-lily.github.io/spider. The official evaluation scripts come from
# github.com/taoyds/test-suite-sql-eval (Apache-2.0), pinned to one commit. Both are checked
# against SHA-256 sums. Nothing is stored in this repository.
set -euo pipefail

DATA="${SPIDER_DATA:-$HOME/data/private-llm-text-to-sql}"
SPIDER_ZIP_ID=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J
SPIDER_ZIP_SHA256=00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b
EVAL_COMMIT=e97acc546ecbee8fa27fa8dbf025ef61493a876c
EVAL_FILES="evaluation.py:7401e4014a8955376a7919c06903a7f0ab403c99e89f94204cd8f4c8e32ae779
exec_eval.py:29d034db28904490c28037537a14fbb0150b6e86cef0049076c0511d6b6b77f7
process_sql.py:927fc564f7a8e34f09f009a2f5564a83fdf95226440dde84c87871fd65fe55a1
parse.py:ef04211a6e1c1e142571157f5c1999613e3451084c044083b2de1977f1f622c5
LICENSE:c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"

mkdir -p "$DATA/download" "$DATA/test-suite-sql-eval"
ZIP="$DATA/download/spider_data.zip"
if [ ! -f "$ZIP" ]; then
  "${PYTHON:-python}" -m gdown "$SPIDER_ZIP_ID" -O "$ZIP"   # about 206 MB
fi
echo "$SPIDER_ZIP_SHA256  $ZIP" | shasum -a 256 -c -

if [ ! -f "$DATA/spider_data/dev.json" ]; then
  unzip -q -o "$ZIP" 'spider_data/dev.json' 'spider_data/tables.json' 'spider_data/dev_gold.sql' \
    'spider_data/README.txt' 'spider_data/database/*' -d "$DATA"
  # The official executor opens databases read-write; read-only files keep a bad query from changing them.
  find "$DATA/spider_data/database" -name '*.sqlite' -exec chmod a-w {} +
fi

for entry in $EVAL_FILES; do
  name="${entry%%:*}"; sha="${entry##*:}"; dest="$DATA/test-suite-sql-eval/$name"
  [ -f "$dest" ] || curl -fsSL -o "$dest" \
    "https://raw.githubusercontent.com/taoyds/test-suite-sql-eval/$EVAL_COMMIT/$name"
  echo "$sha  $dest" | shasum -a 256 -c -
done
echo "Spider data ready in $DATA"
