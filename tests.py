#!/usr/bin/env python3
"""check.py の判定を確かめる小さなテスト。使い方: python3 tests.py（標準ライブラリだけで動く）"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check

TRAVEL = [{"from": "駅", "to": "港", "minutes": 30}, {"from": "会社", "to": "港", "minutes": 300},
          {"from": "居間", "to": "書斎", "minutes": 2}]


def fact(where, start=None, end=None):
    return {"who": "甲", "where": where, "start": start and "D1 " + start, "end": end and "D1 " + end}


def level(a, b, travel=TRAVEL):
    v = check.conflict(a, check.interval(a), b, check.interval(b), travel)
    return v[0] if v else None


CASES = [  # (名前, 記述1, 記述2, 期待する強さ)
    ("境目でも移動時間が足りない（範囲と点）", fact("駅", "21:00", "21:10"), fact("港", "21:10", "21:10"), "矛盾"),
    ("境目でも移動時間が足りない（範囲どうし）", fact("駅", "20:00", "21:00"), fact("港", "21:00", "22:00"), "矛盾"),
    ("滞在の途中に「〜以降」の記述", fact("駅", "20:00", "22:00"), fact("港", "21:00", None), "矛盾"),
    ("滞在の途中に「〜まで」の記述", fact("駅", "20:00", "22:00"), fact("港", None, "21:00"), "矛盾"),
    ("点と「〜以降」が同じ時刻、移動30分", fact("駅", "21:00", "21:00"), fact("港", "21:00", None), "要確認"),
    ("長い滞在の途中だが往復できない外出", fact("会社", "09:00", "18:00"), fact("港", "12:00", "12:30"), "矛盾"),
    ("241分と230分がほぼ全部重なる", fact("駅", "18:00", "22:01"), fact("書斎", "18:00", "21:50"), "矛盾"),
    ("「駅」と「駅前の店」が同じ時刻", fact("駅", "21:00", "21:00"), fact("駅前の店", "21:00", "21:00"), "保留"),
    ("含むだけの地名の移動時間は使わない", fact("駅前の店", "21:00", "21:00"), fact("港", "21:10", "21:10"), None),
    ("滞在の途中の時刻に別の場所", fact("駅", "21:00", "21:10"), fact("港", "21:05", "21:05"), "矛盾"),
    ("長い滞在の途中の短い外出", fact("会社", "09:00", "18:00"), fact("食堂", "12:00", "12:30"), None),
    ("出入りの境目（移動時間は不明）", fact("書斎", "20:00", "21:00"), fact("居間の奥", "21:00", "22:00"), None),
    ("括弧の補足は同じ場所", fact("駅事務室", "21:00", "21:10"), fact("駅事務室（地上）", "21:05", "21:05"), None),
    ("移動時間が足りている", fact("駅", "20:00", "20:30"), fact("港", "21:00", "21:30"), None),
    ("時間帯の終わりと同じ時刻の「〜以降」（移動時間は不明）", fact("駅", "20:50", "21:00"), fact("書斎", "21:00", None), "要確認"),
    ("時間帯の始まりと同じ時刻の「〜まで」（移動時間は不明）", fact("駅", "21:00", "21:10"), fact("書斎", None, "21:00"), "要確認"),
    ("時間帯より後の「〜以降」は両立する", fact("駅", "20:00", "20:30"), fact("書斎", "21:00", None), None),
    # 修正2：時刻の片方だけの記述と、同じ時刻の1点の記述（移動時間は不明）
    ("点と「〜以降」が同じ時刻、移動時間不明", fact("駅", "21:00", "21:00"), fact("食堂", "21:00", None), "要確認"),
    ("点と「〜まで」が同じ時刻、移動時間不明", fact("駅", "21:00", "21:00"), fact("食堂", None, "21:00"), "要確認"),
]

CRIME = {"where": "書斎", "start": "D1 21:25", "end": "D1 21:35"}
ALIBI = [  # (名前, 記述, 犯行現場, 期待)
    ("犯行開始の瞬間だけ隣室にいる", fact("居間", "21:25", "21:25"), "書斎", "part"),
    ("9時〜23時の長い滞在", fact("会社", "09:00", "23:00"), "書斎", "long"),
    ("「21:30以降」だけの記述", fact("駅", "21:30", None), "書斎", "part"),
    ("犯行時間帯を通して別の場所", fact("駅", "21:00", "22:00"), "書斎", "full"),
    ("現場の補足に駅名があっても別の場所", fact("北口駅", "21:00", "22:00"), "時計店の作業場（北口駅前商店街）", "full"),
    ("現場そのものにいる", fact("書斎", "21:00", "22:00"), "書斎", None),
    ("離れた場所にいて戻れない", fact("港", "20:00", "20:10"), "会社", "full"),
]

GOOD = {"characters.json": [{"name": "甲", "role": "容疑者"}],
        "facts.jsonl": [{"kind": "presence", "who": "甲", "where": "駅", "start": "D1 21:00", "end": "D1 21:10",
                         "source": "narration", "certain": True}],
        "travel.json": [], "solution.json": {"culprit": "甲", "reveal_line": 100, "clues": [], "crime": CRIME}}
BROKEN = [  # (名前, 上書きするファイル)
    ("事実の行がリスト", {"facts.jsonl": [[1, 2]]}),
    ("who がリスト", {"facts.jsonl": [dict(GOOD["facts.jsonl"][0], who=["甲"])]}),
    ("who が数値", {"facts.jsonl": [dict(GOOD["facts.jsonl"][0], who=5)]}),
    ("where が数値", {"facts.jsonl": [GOOD["facts.jsonl"][0], dict(GOOD["facts.jsonl"][0], where=3, start="D1 21:05", end="D1 21:05")]}),
    ("crime が文字列", {"solution.json": dict(GOOD["solution.json"], crime="書斎")}),
    ("clues の要素が文字列", {"solution.json": dict(GOOD["solution.json"], clues=["x"])}),
    ("characters が辞書", {"characters.json": {"a": 1}}),
    ("時刻が 25:99", {"facts.jsonl": [dict(GOOD["facts.jsonl"][0], start="D1 25:99")]}),
    ("犯人が書かれていない", {"solution.json": dict(GOOD["solution.json"], culprit=None)}),
    ("facts.jsonl が無い", {"facts.jsonl": None}),
]


def run_dir(files):
    with tempfile.TemporaryDirectory() as d:
        for name, v in files.items():
            if v is None:
                continue
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                if name.endswith(".jsonl"):
                    f.write("\n".join(json.dumps(x, ensure_ascii=False) for x in v))
                else:
                    json.dump(v, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(HERE, "check.py"), d], capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr


def firm(where, start, end, who="甲", line=10):
    return {"kind": "presence", "who": who, "where": where, "start": start, "end": end,
            "source": "narration", "certain": True, "line": line}


EXTRA = [  # (名前, 上書きするファイル, 出力に含まれるべき文字列, 含まれてはいけない文字列)
    # 修正1：別名表の値・キーの括弧と空白は、norm_place と同じく取り除いてから引く
    ("別名の値に括弧があっても同じ場所", {"places.json": {"町": "Ｈ市（町）"}, "facts.jsonl": [
        firm("町", "D1 21:00", "D1 21:10"), firm("Ｈ市（町）", "D1 21:05", "D1 21:05", line=11)]},
     "（地の文どうし）：矛盾 0 件、要確認 0 件、保留 0 件", None),
    ("別名のキーに括弧があっても引ける", {"places.json": {"店（表）": "煙草屋の店"}, "facts.jsonl": [
        firm("店", "D1 21:00", "D1 21:10"), firm("煙草屋の店", "D1 21:05", "D1 21:05", line=11)]},
     "（地の文どうし）：矛盾 0 件、要確認 0 件、保留 0 件", None),
    ("別名の値の空白も取り除く", {"places.json": {"店": "煙草屋の 店"}, "facts.jsonl": [
        firm("店", "D1 21:00", "D1 21:10"), firm("煙草屋の店", "D1 21:05", "D1 21:05", line=11)]},
     "（地の文どうし）：矛盾 0 件、要確認 0 件、保留 0 件", None),
    # 修正3：犯行時間帯に現場（または包含関係の場所）にいる記述は「見つからない」と分けて表示する
    ("現場にいる記述は「見つからない」と分ける", {"facts.jsonl": [firm("書斎", "D1 21:00", "D1 22:00", line=12)]},
     "甲：地の文で、犯行時間帯に現場にいる（12行）", "見つからない"),
    ("包含関係の場所は「同じ場所か決められない」と表示", {"facts.jsonl": [firm("書斎の机の前", "D1 21:30", "D1 21:30", line=13)]},
     "甲：地の文で、犯行時間帯に現場と包含関係の場所にいる（13行）。同じ場所か決められない", "見つからない"),
    ("犯行時間帯の外に現場にいても「見つからない」", {"facts.jsonl": [firm("書斎", "D1 20:00", "D1 20:10", line=14)]},
     "甲：犯行時間帯の居場所を示す記述が見つからない", "現場にいる"),
    ("「18:00以降に現場」だけでは、犯行時間帯に現場にいるとはしない", {"facts.jsonl": [firm("書斎", "D1 18:00", None, line=15)]},
     "甲：犯行時間帯の居場所を示す記述が見つからない", "現場にいる"),
    ("現場にいる容疑者もアリバイ未確定に数える", {
        "characters.json": [{"name": "甲", "role": "容疑者"}, {"name": "乙", "role": "容疑者"}],
        "solution.json": dict(GOOD["solution.json"], culprit="乙"),
        "facts.jsonl": [firm("書斎", "D1 21:00", "D1 22:00", line=12)]},
     "地の文でアリバイが確定していない容疑者が 1 人いる：甲", None),
    # 別エージェントのレビュー（2026-12-02）で見つかった点
    ("犯人に地の文のアリバイがあれば、そう書く（「犯人だけ」と書かない）", {
        "characters.json": [{"name": "甲", "role": "容疑者"}, {"name": "乙", "role": "容疑者"}],
        "solution.json": dict(GOOD["solution.json"], culprit="乙"),
        "facts.jsonl": [firm("駅", "D1 21:00", "D1 22:00", who="甲", line=11), firm("駅", "D1 21:00", "D1 22:00", who="乙", line=12)]},
     "犯人（乙）は、地の文で犯行時間帯を通して別の場所にいる", "犯人（乙）だけ"),
    ("全員にアリバイがあれば「いない」と書く", {
        "characters.json": [{"name": "甲", "role": "容疑者"}, {"name": "乙", "role": "容疑者"}],
        "solution.json": dict(GOOD["solution.json"], culprit="乙"),
        "facts.jsonl": [firm("駅", "D1 21:00", "D1 22:00", who="甲", line=11), firm("駅", "D1 21:00", "D1 22:00", who="乙", line=12)]},
     "地の文でアリバイが確定していない容疑者はいない", None),
    ("読めない終了時刻を「〜以降」に化けさせない", {"facts.jsonl": [
        firm("駅", "D1 21:00", "D1 24:00", line=11), firm("港", "D1 23:00", "D1 23:00", line=12)]},
     "時刻が読めない記述 1 件", None),
    ("別の場所と現場の両方の記述があれば、アリバイ確定に数えない", {"facts.jsonl": [
        firm("駅", "D1 21:00", "D1 22:00", line=11), firm("書斎", "D1 21:30", "D1 21:30", line=12)]},
     "別の場所にいる記述（11行）と現場にいる記述（12行）の両方がある", "通して別の場所にいる"),
    ("reveal_line が数字の文字列でも後出しを判定する", {
        "solution.json": dict(GOOD["solution.json"], reveal_line="100",
                              clues=[{"what": "手紙", "presented_line": 150}])},
     "提示が解決編の開始（100行）より後", None),
]


def main():
    bad = 0
    for name, a, b, want in CASES:
        got = level(a, b)
        got2 = level(b, a)                          # 順番を入れ替えても同じ結果になること
        ok = got == want and got2 == want
        bad += not ok
        print("%s 重なり：%s → %s（期待 %s）" % ("○" if ok else "×", name, got if got == got2 else "%s／%s" % (got, got2), want))
    civ = check.interval(CRIME)
    for name, f, where, want in ALIBI:
        c = civ if where == "書斎" or where.startswith("時計店") else check.interval({"start": "D1 20:40", "end": "D1 20:55"})
        got = check.alibi_kind(f, check.interval(f), c, where, TRAVEL)
        bad += got != want
        print("%s アリバイ：%s → %s（期待 %s）" % ("○" if got == want else "×", name, got, want))
    for name, over in BROKEN:
        rc, out, err = run_dir(dict(GOOD, **over))
        ok = "Traceback" not in err and (rc == 0 or (over.get("facts.jsonl", 1) is None and "facts.jsonl" in err))
        bad += not ok
        print("%s 壊れた入力：%s → 終了コード %d" % ("○" if ok else "×", name, rc))
    rc, out, err = run_dir(dict(GOOD, **{"solution.json": dict(GOOD["solution.json"], clues=[
        {"desc": "a", "presented_line": "50"}, {"desc": "b", "presented_line": "150"}, {"desc": "c", "presented_line": None}])}))
    ok = "警告 2 件／手がかり 3 件" in out
    bad += not ok
    print("%s 手がかり：行番号が文字列でも判定する" % ("○" if ok else "×"))
    for name, over, want, avoid in EXTRA:
        rc, out, err = run_dir(dict(GOOD, **over))
        ok = rc == 0 and want in out and (avoid is None or avoid not in out)
        bad += not ok
        print("%s 出力：%s" % ("○" if ok else "×", name))
    print("\n失敗 %d 件" % bad)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
