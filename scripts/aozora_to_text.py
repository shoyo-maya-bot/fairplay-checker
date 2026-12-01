#!/usr/bin/env python3
"""青空文庫の XHTML（手元に保存したもの、Shift_JIS）を、1段落1行の UTF-8 テキストに直す。

使い方:
    python3 scripts/aozora_to_text.py <本文.html> <図書カードのURL> <出力.txt>

例:
    python3 scripts/aozora_to_text.py text1271.html \\
        https://www.aozora.gr.jp/cards/000236/card1271.html kan-no-yobare.txt

- ルビ（rt/rp）と注記（［＃...］）を取り除く。外字の画像は alt の説明を〔外字：...〕として残す。
- 先頭に「# 」で始まるコメント行を付ける（作品名・著者・図書カード・底本の情報3行・処理の説明）。
  facts.jsonl の line は、このコメント行も含めた出力ファイルの行番号。
- ネットワークからは取得しない。本文の XHTML は青空文庫から各自で保存する。
- 標準ライブラリだけで動く。
"""
import html
import re
import sys


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def convert(raw, card_url):
    """XHTML の文字列から、(先頭のコメント行, 本文の行) を作る。"""
    title = re.search(r'<h1 class="title">(.*?)</h1>', raw, re.S)
    author = re.search(r'<h2 class="author">(.*?)</h2>', raw, re.S)
    m = re.search(r'<div class="main_text">(.*?)<div class="bibliographical_information">', raw, re.S)
    if not (title and author and m):
        raise SystemExit("青空文庫の XHTML の形になっていません（題名・著者・本文のどれかが見つからない）")

    body = m.group(1)
    body = re.sub(r"<rp>.*?</rp>|<rt>.*?</rt>", "", body, flags=re.S)
    body = re.sub(r'<img[^>]*class="gaiji"[^>]*alt="([^"]*)"[^>]*/?>', r"〔外字：\1〕", body)
    body = re.sub(r'<span class="notes">.*?</span>', "", body, flags=re.S)
    body = re.sub(r"［＃[^］]*］", "", body)
    body = re.sub(r"<br\s*/?>", "\n", body)
    body = re.sub(r"</h[1-6]>|</div>", "\n", body)
    body = strip_tags(body)
    body = html.unescape(body)
    # 段落の先頭の全角空白（字下げ）を1つだけ外す
    lines = [l.strip().replace("　", "", 1) if l.startswith("　") else l.strip() for l in body.split("\n")]
    lines = [l.rstrip() for l in lines if l.strip()]

    info = re.search(r'<div class="bibliographical_information">(.*?)</div>', raw, re.S)
    binfo = strip_tags(info.group(1)) if info else ""
    bib = [l.strip() for l in html.unescape(binfo).split("\n") if l.strip()][:3]   # 底本・発行・底本の親本

    out = ["# 作品名：%s" % strip_tags(title.group(1)).strip(),
           "# 著者：%s" % strip_tags(author.group(1)).strip(),
           "# 図書カード：%s" % card_url]
    out += ["# %s" % b for b in bib]
    out.append("# 本文の処理：ルビ・注記・見出しタグを除去し、1段落1行にした（本ファイルの行番号＝facts の line）")
    return out, lines


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__.split("例:")[0].strip())
    src, card_url, dst = sys.argv[1:4]
    raw = open(src, "rb").read().decode("cp932", errors="replace")
    head, lines = convert(raw, card_url)
    with open(dst, "w", encoding="utf-8") as f:
        for l in head + lines:
            f.write(l + "\n")
    print("%s：%d 行（先頭のコメント %d 行、本文 %d 行）" % (dst, len(head) + len(lines), len(head), len(lines)))


if __name__ == "__main__":
    main()
