#!/usr/bin/env python3
"""推理小説のフェアプレイ検証器。
抽出済みの事実（data/*.json）を読み、機械的に確かめられる4種類の警告を出す。
  A. 同じ人物が同じ時間帯に別の場所にいる（地の文どうし）
  B. 証言と地の文の食い違い（意図した嘘＝手がかりの可能性もある）
  C. 解決編の手がかりが、解決編より前に提示されていない
  D. 犯行時間帯に、地の文で居場所が確定していない容疑者（別解の余地）
警告には強さがある。「矛盾」＝どう読んでも両立しない。「要確認」＝読み方しだいで両立する。
「保留」＝場所の表記が包含関係（例：「駅」と「駅前の店」）で、同じ場所か別の場所か決められない。
使い方: python3 check.py [dataフォルダ] > report.md
標準ライブラリだけで動く。警告は「候補」であり、最終判断は人が行う。
"""
import datetime, json, os, re, sys

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"   # 引数が無ければ、今いるフォルダの data を読む


def load_json(name, default):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8-sig") as f:
            v = json.load(f)
    except (OSError, ValueError) as e:
        raise SystemExit("%s が読めません: %s" % (name, e))
    return v if isinstance(v, type(default)) else default


def load_facts():
    path = os.path.join(DATA, "facts.jsonl")
    if not os.path.exists(path):
        raise SystemExit("facts.jsonl がありません: %s" % path)
    facts, skipped = [], 0
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError) as e:
        raise SystemExit("facts.jsonl が読めません（UTF-8 で保存してください）: %s" % e)
    for i, line in enumerate(lines, 1):
        line = line.strip()
        if not line:
            continue
        try:
            v = json.loads(line)
        except ValueError as e:
            raise SystemExit("facts.jsonl の %d 行目が読めません: %s" % (i, e))
        if not isinstance(v, dict):
            skipped += 1
            continue
        for k in ("who", "where"):              # 型が違う値は「書かれていない」として扱う
            if v.get(k) is not None and not isinstance(v[k], str):
                v[k] = None
        facts.append(v)
    return facts, skipped


def to_minutes(s):
    """時刻の文字列を (基準の種類, 分) に直す。種類が違うものどうしは比べない。"""
    if not isinstance(s, str):
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}) (\d{1,2}):(\d{2})", s.strip())
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        if h > 23 or mi > 59:
            return None
        try:
            day = datetime.date(y, mo, d).toordinal()
        except ValueError:
            return None
        return ("date", day * 1440 + h * 60 + mi)
    m = re.fullmatch(r"D(\d+) (\d{1,2}):(\d{2})", s.strip())
    if m:
        d, h, mi = map(int, m.groups())
        if h > 23 or mi > 59:
            return None
        return ("day", d * 1440 + h * 60 + mi)
    return None


def interval(fact):
    """(基準の種類, 開始, 終了, 形) を返す。形は次の3つ。
    range  ＝開始と終了の両方が書かれている（同じ時刻なら1点）
    after  ＝開始だけ（「退勤後」など、その時刻より後）
    before ＝終了だけ（「〜まで」）
    時刻が読めない、終了が開始より前、などは None。"""
    s, e = fact.get("start"), fact.get("end")
    a, b = to_minutes(s), to_minutes(e)
    if a is None and b is None:
        return None
    if (a is None and s not in (None, "")) or (b is None and e not in (None, "")):
        return None   # 書かれているのに読めない時刻を「書かれていない」扱いにしない
    if a is None:
        return (b[0], b[1], b[1], "before")
    if b is None:
        return (a[0], a[1], a[1], "after")
    if a[0] != b[0] or b[1] < a[1]:
        return None
    return (a[0], a[1], b[1], "range")


ALIAS = {}  # places.json（別名→正式な名前）があれば読み込む


def clean_place(s):
    """補足の括弧と空白を外す。別名表のキーと値にも同じ処理をかける。"""
    if not isinstance(s, str):
        return ""
    s = re.sub(r"[（(][^（）()]*[）)]", "", s)      # 補足の括弧は外す
    return re.sub(r"\s+", "", s)


def set_aliases(table):
    """places.json の中身（別名→正式な名前）を ALIAS に入れる。キーも値も clean_place を通す。"""
    ALIAS.clear()
    for k, v in table.items():
        k, v = clean_place(k), clean_place(v)
        if k and v:
            ALIAS[k] = v


def norm_place(s):
    s = clean_place(s)
    return ALIAS.get(s, s)


def place_rel(a, b):
    """same＝同じ表記（別名の表を通したあと）／nested＝片方がもう片方を含む／diff＝別の場所／None＝判定できない"""
    a, b = norm_place(a), norm_place(b)
    if not a or not b:
        return None
    if a == b:
        return "same"
    if a in b or b in a:
        return "nested"
    return "diff"


def travel_minutes(travel, a, b):
    """移動時間は、表記が一致する組だけから引く（含むだけの地名は使わない）。"""
    best = None
    for t in travel:
        if not isinstance(t, dict) or isinstance(t.get("minutes"), bool) or not isinstance(t.get("minutes"), (int, float)):
            continue
        if (place_rel(t.get("from"), a) == "same" and place_rel(t.get("to"), b) == "same") or \
           (place_rel(t.get("from"), b) == "same" and place_rel(t.get("to"), a) == "same"):
            best = t["minutes"] if best is None else min(best, t["minutes"])
    return best


def located(facts):
    out, dropped = [], 0
    for f in facts:
        if f.get("kind") not in ("presence", "action", "transit"):
            continue
        if not f.get("who") or not f.get("where"):
            continue
        iv = interval(f)
        if iv is None:
            if f.get("start") or f.get("end"):
                dropped += 1                      # 時刻は書かれているが読めなかった
            continue
        out.append((f, iv))
    return out, dropped


LONG_STAY = 240   # これより長い滞在（勤務時間など）は「ずっとその場にいた」とはみなさない
SHORT_MAX = 60    # 長い滞在の途中の外出として認める長さの上限


def long_exempt(l0, l1, s0, s1, need):
    """長い滞在（l0〜l1）の途中の短い外出（s0〜s1）として両立するか。往復の移動時間が収まることも条件。"""
    if not (l1 - l0 > LONG_STAY and s1 - s0 <= SHORT_MAX):
        return False
    n = need or 0
    return l0 <= s0 - n and s1 + n <= l1


def timing(iva, ivb, need):
    """時間だけを見て、2つの記述が両立しないときに (強さ, 理由) を返す。両立するなら None。"""
    a0, a1, am = iva[1], iva[2], iva[3]
    b0, b1, bm = ivb[1], ivb[2], ivb[3]

    def too_close(gap, level, note=""):
        if need is not None and gap < need:
            return (level, "移動に%g分かかるのに、間が%d分しかない%s" % (need, gap, note))
        return None

    if am != "range" and bm != "range":          # どちらも片方の時刻しか無い
        return too_close(abs(a0 - b0), "要確認", "（どちらも時刻の片方が書かれていない）")
    if am != "range" or bm != "range":           # 片方だけ、時刻の片方しか無い
        r0, r1, x, m = (a0, a1, b0, bm) if am == "range" else (b0, b1, a0, am)
        label = "「〜以降」" if m == "after" else "「〜まで」"
        if need is None and ((m == "after" and x == r1) or (m == "before" and x == r0)):
            # 別の場所にいる記述の端と同じ時刻。移動時間が分からないので、両立するか決められない
            return ("要確認", "%sの記述が、別の場所にいる記述の端と同じ時刻（移動時間は不明）" % label)
        if r0 < x < r1:                           # どちらの読み方でも、別の場所にいる時間の途中
            if long_exempt(r0, r1, x, x, need):
                return None
            return ("矛盾", "%sの記述が、別の場所にいる時間帯の途中にある" % label)
        if r1 > r0 and ((m == "after" and x == r0) or (m == "before" and x == r1)):
            return ("要確認", "%sの記述が、別の場所にいる時間帯と同じ時刻から重なる" % label)
        gap = 0 if r0 <= x <= r1 else (r0 - x if x < r0 else x - r1)
        return too_close(gap, "要確認", "（片方は時刻の片方が書かれていない）")

    lo, hi = max(a0, b0), min(a1, b1)
    if lo > hi:
        return too_close(lo - hi, "矛盾")
    if lo == hi and (a0 != a1 or b0 != b1):
        # 重なりが1点だけのとき、その時刻が両方の端なら出入りの境目。境目でも移動時間は要る
        edge_a = a0 == a1 or lo in (a0, a1)
        edge_b = b0 == b1 or lo in (b0, b1)
        if edge_a and edge_b:
            return too_close(0, "矛盾")
    if long_exempt(a0, a1, b0, b1, need) or long_exempt(b0, b1, a0, a1, need):
        return None                               # 長い滞在の途中の短い外出
    return ("矛盾", "時間帯が重なっている")


def conflict(fa, iva, fb, ivb, travel):
    """同じ人物の2つの記述を比べ、(強さ, 理由) を返す。強さは「矛盾」「要確認」「保留」。問題なければ None。"""
    if iva[0] != ivb[0]:
        return None
    rel = place_rel(fa.get("where"), fb.get("where"))
    if rel in (None, "same"):
        return None
    if rel == "nested":
        v = timing(iva, ivb, None)
        return ("保留", "場所の表記が包含関係。別の場所なら「%s」" % v[1]) if v and v[0] == "矛盾" else None
    return timing(iva, ivb, travel_minutes(travel, fa.get("where"), fb.get("where")))


def fmt(f):
    who = f.get("who") or "—"
    t = f.get("time_text") or f.get("start") or f.get("end") or "時刻不明"
    return "%s行 %s／%s／%s：%s" % (f.get("line"), who, t, f.get("where") or "場所不明", f.get("what") or "")


def alibi_kind(f, iv, civ, crime_where, travel):
    """犯行時間帯について、この記述がどこまでアリバイになるか。
    full＝犯行時間帯のどの時点でも現場にいられない／part＝一部の時間だけ別の場所／long＝長い滞在の記述で途中の外出を否定できない
    None＝関係しない。"""
    if iv[0] != civ[0] or place_rel(f.get("where"), crime_where) != "diff":
        return None
    need = travel_minutes(travel, f.get("where"), crime_where) or 0
    c0, c1 = civ[1], civ[2]
    if iv[3] != "range":
        return "part" if c0 <= iv[1] <= c1 else None
    s, e = iv[1], iv[2]
    if e < c0 or c1 < s:
        if s - need <= c0 and c1 <= e + need:      # 離れた場所にいて、移動時間を足すと犯行時間帯をおおう
            return "full"
        return None
    if e - s > LONG_STAY:
        return "long"
    return "full" if s - need <= c0 and c1 <= e + need else "part"


def at_scene(f, iv, civ, crime_where):
    """地の文のこの記述が、犯行時間帯に現場にいることを示すか。
    scene＝現場と同じ場所／near＝現場と包含関係の場所（同じ場所か決められない）／None＝示さない。
    時刻の片方だけの記述は、その時刻が犯行時間帯の中にあるときだけ使う（alibi_kind と同じ扱い）。"""
    if iv[0] != civ[0]:
        return None
    rel = place_rel(f.get("where"), crime_where)
    if rel not in ("same", "nested"):
        return None
    c0, c1 = civ[1], civ[2]
    if iv[3] != "range":
        hit = c0 <= iv[1] <= c1
    else:
        hit = iv[1] <= c1 and c0 <= iv[2]
    if not hit:
        return None
    return "scene" if rel == "same" else "near"


def lines_of(fs):
    seen = []
    for f in fs:
        n = str(f.get("line"))
        if n not in seen:
            seen.append(n)
    return "、".join(seen[:3])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # Windows の既定の文字コードで落ちないようにする
    facts, skipped = load_facts()
    chars = [c for c in load_json("characters.json", []) if isinstance(c, dict)]
    travel = [t for t in load_json("travel.json", []) if isinstance(t, dict)]
    sol = load_json("solution.json", {})
    set_aliases({k: v for k, v in load_json("places.json", {}).items() if isinstance(v, str)})
    names = {c.get("name") for c in chars if isinstance(c.get("name"), str)}
    loc, dropped = located(facts)
    firm = [(f, iv) for f, iv in loc if f.get("source") == "narration" and f.get("certain") is True]
    told = [(f, iv) for f, iv in loc if f.get("source") == "testimony"]

    a_warn, b_warn = [], []
    for i in range(len(firm)):
        for j in range(i + 1, len(firm)):
            (fa, iva), (fb, ivb) = firm[i], firm[j]
            if fa["who"] != fb["who"]:
                continue
            v = conflict(fa, iva, fb, ivb, travel)
            if v:
                a_warn.append((v[0], v[1], fa, fb))
    for ft, ivt in told:
        for fn, ivn in firm:
            if ft["who"] != fn["who"]:
                continue
            v = conflict(ft, ivt, fn, ivn, travel)
            if v:
                b_warn.append((v[0], v[1], ft, fn))

    clues = [c for c in (sol.get("clues") or []) if isinstance(c, dict)] if isinstance(sol.get("clues"), list) else []
    c_warn = []
    reveal = sol.get("reveal_line")
    if isinstance(reveal, str) and reveal.strip().isdigit():
        reveal = int(reveal.strip())
    if isinstance(reveal, bool) or not isinstance(reveal, int):
        reveal = None
    for c in clues:
        p = c.get("presented_line")
        if isinstance(p, str) and p.strip().isdigit():
            p = int(p.strip())
        if p is None:
            c_warn.append(("解決編より前の提示が見つからない", c))
        elif isinstance(p, bool) or not isinstance(p, int):
            c_warn.append(("提示の行番号が読めない", c))
        elif isinstance(reveal, int) and p >= reveal:
            c_warn.append(("提示が解決編の開始（%d行）より後" % reveal, c))

    crime = sol.get("crime") if isinstance(sol.get("crime"), dict) else {}
    civ = interval(crime) if crime else None
    if civ and civ[3] != "range":
        civ = None
    suspects = sol.get("suspects") if isinstance(sol.get("suspects"), list) else None
    if not suspects:
        suspects = [c.get("name") for c in chars if c.get("role") == "容疑者"]
    suspects = [s for s in suspects if isinstance(s, str)]
    d_rows = []
    if civ:
        for s in suspects:
            got = {"full": [], "part": [], "long": [], "told": [], "scene": [], "near": []}
            for f, iv in firm:
                if f["who"] == s:
                    k = alibi_kind(f, iv, civ, crime.get("where"), travel)
                    if k:
                        got[k].append(f)
                    else:
                        k = at_scene(f, iv, civ, crime.get("where"))
                        if k:
                            got[k].append(f)
            for f, iv in told:
                if f["who"] == s and alibi_kind(f, iv, civ, crime.get("where"), travel):
                    got["told"].append(f)
            d_rows.append((s, got))

    unknown_who = sorted({f["who"] for f in facts if f.get("who") and f["who"] not in names})
    kinds = {}
    for f in facts:
        k = f.get("kind") if isinstance(f.get("kind"), str) else "種類なし"
        kinds[k] = kinds.get(k, 0) + 1

    def count(ws, level):
        return sum(1 for w in ws if w[0] == level)

    p = print
    p("# フェアプレイ検証レポート\n")
    p("- 事実 %d 件（%s）" % (len(facts), "、".join("%s %d" % (k, v) for k, v in sorted(kinds.items()))))
    p("- うち、人物・場所・時刻がそろっていて検証に使えたもの %d 件（地の文で確定 %d、証言 %d）" % (len(loc), len(firm), len(told)))
    p("- 人物 %d 人、移動情報 %d 件（うち所要時間つき %d 件）、解決編の手がかり %d 件" % (
        len(chars), len(travel), sum(1 for t in travel if isinstance(t.get("minutes"), (int, float)) and not isinstance(t.get("minutes"), bool)), len(clues)))
    if skipped or dropped:
        p("- 読めずに外した記述：形が違う行 %d 件、時刻が読めない記述 %d 件" % (skipped, dropped))
    if unknown_who:
        p("- 人物一覧に無い名前が事実に出てくる: %s" % "、".join(unknown_who))

    def section(title, ws, first, second, lead=None):
        p("\n## %s：矛盾 %d 件、要確認 %d 件、保留 %d 件\n" % (title, count(ws, "矛盾"), count(ws, "要確認"), count(ws, "保留")))
        if lead:
            p(lead + "\n")
        for level in ("矛盾", "要確認", "保留"):
            for lv, why, fa, fb in ws:
                if lv == level:
                    p("- 【%s】%s\n  - %s\n  - %s" % (lv, why, first(fa), second(fb)))

    section("A. 同じ人物が同じ時間帯に別の場所にいる（地の文どうし）", a_warn, fmt, fmt)
    section("B. 証言と地の文の食い違い", b_warn,
            lambda f: "証言（%s）：%s" % (f.get("speaker") or "不明", fmt(f)), lambda f: "地の文：%s" % fmt(f),
            "意図した嘘（手がかり）の場合もあるので、解決編で回収されているかを確かめる。")
    p("\n## C. 解決編の手がかりの事前提示：警告 %d 件／手がかり %d 件\n" % (len(c_warn), len(clues)))
    if reveal is None and clues:
        p("solution.json の reveal_line が無い（または数字でない）ため、「提示が解決編より後」の判定はしていない。\n")
    for why, c in c_warn:
        p("- %s：%s（解決編 %s行）" % (why, c.get("desc"), c.get("used_line")))
    p("\n## D. 犯行時間帯の居場所（別解の余地）\n")
    culprit = sol.get("culprit") if isinstance(sol.get("culprit"), str) else None
    cname = culprit or "不明"
    if not civ:
        p("犯行の時間帯が特定できないため、判定していない。")
    else:
        p("犯行：%s／%s〜%s（%s行）\n" % (crime.get("where"), crime.get("start"), crime.get("end"), crime.get("line")))
        open_ = []
        for s, got in d_rows:
            if got["full"] and (got["scene"] or got["near"]):
                open_.append(s)
                p("- %s：地の文に、別の場所にいる記述（%s行）と現場にいる記述（%s行）の両方がある。A の警告を確かめる" % (
                    s, lines_of(got["full"]), lines_of(got["scene"] or got["near"])))
                continue
            if got["full"]:
                p("- %s：地の文で、犯行時間帯を通して別の場所にいる（%s行）" % (s, lines_of(got["full"])))
                continue
            open_.append(s)
            if got["scene"]:                          # 現場にいる記述は、アリバイが無いことの裏付け（数え方は変えない）
                p("- %s：地の文で、犯行時間帯に現場にいる（%s行）" % (s, lines_of(got["scene"])))
            elif got["near"]:
                p("- %s：地の文で、犯行時間帯に現場と包含関係の場所にいる（%s行）。同じ場所か決められない" % (s, lines_of(got["near"])))
            elif got["part"]:
                p("- %s：地の文で別の場所にいるのは、犯行時間帯の一部だけ（%s行）" % (s, lines_of(got["part"])))
            elif got["long"]:
                p("- %s：%d時間を超える滞在の記述だけ（%s行）。途中の外出を否定できない" % (s, LONG_STAY // 60, lines_of(got["long"])))
            elif got["told"]:
                p("- %s：証言だけが別の場所を示す（%s行）。地の文の裏付けなし" % (s, lines_of(got["told"])))
            else:
                p("- %s：犯行時間帯の居場所を示す記述が見つからない" % s)
        others = [s for s in open_ if s != culprit]
        p("")
        if not d_rows:
            p("容疑者が1人も指定されていない（solution.json の suspects か、characters.json の role）。")
        if culprit and culprit not in suspects:
            p("犯人（%s）は容疑者の一覧に入っていない。" % culprit)
        elif culprit and culprit not in open_:
            p("犯人（%s）は、地の文で犯行時間帯を通して別の場所にいる。そのアリバイを崩す根拠が解決編にあるかを確かめる。" % culprit)
        if others:
            p("犯人（%s）以外にも、地の文でアリバイが確定していない容疑者が %d 人いる：%s。" % (cname, len(others), "、".join(others)))
            p("この人たちを解決編の推理が別の根拠で除外しているかを確かめる。")
        elif culprit in open_:
            p("地の文でアリバイが確定していない容疑者は、犯人（%s）だけ。" % cname)
        elif d_rows:
            p("地の文でアリバイが確定していない容疑者はいない。")


if __name__ == "__main__":
    main()
