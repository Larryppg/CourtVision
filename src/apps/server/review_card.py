"""Offline, printable review for the already authorized and scoped report payload."""
import json
from html import escape

from src.apps.server.reporting import selected_pair
from src.apps.server.shots import ACROSS, CRITERIA, DEPTH

OUTCOMES = {"lost": "丢分", "saved": "成功救回", "won": "得分"}
SOURCES = {"manual": "人工分区", "model": "模型候选", "reviewed_model": "人工复核模型",
           "simulated": "模拟", "import": "导入观测"}


def short(value, limit=72):
    text = " ".join(str(value).split())
    return escape(text[:limit] + ("…" if len(text) > limit else ""))


def timecode(ms):
    return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"


def frame_label(item):
    text = timecode(item["t_ms"])
    if item.get("frame_index") is not None:
        text += f' · 第 {item["frame_index"] + 1} 帧'
    if item.get("pts") is not None:
        text += f' · PTS {item["pts"]} × {item["time_base_num"]}/{item["time_base_den"]}'
    return escape(text)


def choose_pair(data):
    if data.get("card"):
        return data["card"]
    shots = data["shots"]
    if not shots:
        return None
    linked = (data.get("branch") or {}).get("shot_ref")
    source = next((s for s in shots if s["id"] == linked), None)
    if not source:
        source = next((s for s in shots if s["outcome"] == "lost"), shots[0])
    return selected_pair(shots, source["id"], None, "team,hitter_depth")


def shot_panel(label, shot, names):
    if not shot:
        return f"<article><b>{label}</b><h2>暂无可用对照拍</h2><p>可换用整场报告，或在逐拍复盘中补齐证据后重查。</p></article>"
    team = shot.get("outcome_team")
    result = ((team + " 队" if team else "队伍未知 · ") + OUTCOMES[shot["outcome"]]
              if shot["outcome"] else "结果待记")
    hitter = shot["hitter_id"]
    player = names.get(hitter, "击球者未知") + ("" if shot["hitter_confirmed"] else "（待确认）")
    pos = next((p for p in shot["positions"] if p["player_id"] == hitter), None)
    zone = "分区待补"
    if pos and pos.get("zone"):
        depth, lane = pos["zone"].split("-")
        zone = DEPTH[depth] + ACROSS[lane] + " · " + SOURCES.get(pos.get("zone_source"), "来源待核")
    original = shot.get("source_ref", {}).get("original")
    clip = (f'<small>源片 {short(original["file"], 40)} · {frame_label({**original, "t_ms": original["relative_ms"]})}</small>'
            if original else "")
    note = shot.get("note") or "暂无复盘备注"
    return (f'<article><b>{label} · {short(shot["id"], 10)} · v{shot["rev"]}</b><h2>{escape(result)}</h2>'
            f'<small>回合 {short(shot["rally_id"], 36)} · 近端 {escape(shot["near_team"])} 队</small>'
            f'<small>{frame_label(shot)}</small>{clip}'
            f'<p>{short(player, 30)} · {escape(zone)}</p><p>{short(note)}</p></article>')


def action_panel(pair):
    items = []
    authors = set()
    for label, shot in (("争议拍", pair["source"]), ("对照拍", pair.get("comparison"))):
        if not shot:
            continue
        if shot.get("adjustment"):
            items.append(f'<p>{label} · 标拍结论　{short(shot["adjustment"])}</p>')
        for action in shot.get("actions", []):
            authors.add(action["actor_id"])
            items.append(f'<p>{label} · 成员 {short(action["actor_id"], 10)} · v{action["rev"]}'
                         f'　{short(action["text"])}</p>')
    if not authors:
        items.append("<p>暂无个人行动。回到这一拍，分别填写「我的下场调整」。</p>")
    elif len(authors) == 1:
        items.append("<small>当前仅一位成员记录了行动。</small>")
    return "".join(items[:4]) + ("<small>其余记录见下方全文</small>" if len(items) > 4 else "")


def tactics_panel(data, pair):
    branch, tactics = data.get("branch"), data.get("tactics")
    if not branch or not tactics:
        return ""
    source = pair and pair["source"]
    reference = short(branch.get("reference_revision") or "未绑定", 36)
    heading = (f'<h2>战术假设 · v{branch["rev"]}</h2><small>方案原始帧 {timecode(branch["t_ms"])}'
               f' · {escape(tactics["team"])} 队 · 假设 {tactics["proposed_count"]} 人 · 方案参考版本 {reference}</small>')
    if source and (branch.get("shot_ref") != source["id"] or branch.get("shot_frame_id") != source["frame_id"]
                   or branch["t_ms"] != source["t_ms"]):
        return heading + "<p>方案原始帧与争议拍未能对应，不能比较本拍覆盖。</p>"
    delta = tactics.get("difference")
    if not delta:
        return heading + "<p>仅作纯战术示意，缺少可比的同帧站位。</p>"
    return (heading + f'<p>观测站位 {tactics["actual_count"]} 人 · 同一假设速度 {branch["speed_m_s"]} m/s'
            f' · 时间窗 {branch["window_s"]} s</p>'
            f'<p>半场覆盖估计　观测站位 {tactics["actual"]["union"]:.1%} → 假设站位 {tactics["assumption"]["union"]:.1%}'
            f'　新增 {delta["gained"]:.1%} · 让出 {delta["lost"]:.1%} · 重叠 {delta["overlap"]:.1%}</p>')


def annotation_row(note):
    point = note.get("pixel_norm")
    kind = f"画面 · 归一化位置 {escape(str(point))}" if point else "文字"
    link = {"time_only": " · 仅记录时间", "unique_time": " · 按唯一时间匹配"}.get(note.get("frame_link"), "")
    return (f'<li><small>{frame_label(note)}{link} · {kind} · 作者 {escape(note["actor_id"])} · v{note["rev"]}</small>'
            f'<p>{escape(note["text"])}</p></li>')


STYLE = """
*{box-sizing:border-box}body{margin:auto;max-width:940px;padding:4vw 20px;background:#eef3f4;
color:#142d36;font:16px/1.55 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;
overflow-wrap:anywhere}main,details{padding:26px;background:white;border-radius:16px;margin-bottom:16px}
header{border-top:5px solid #006c6b;padding-top:14px}h1,h2,p{margin:8px 0}h1{font-size:28px}
h2{font-size:19px}small{display:block;color:#4f626a}b,summary{color:#006c6b}summary{cursor:pointer}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:20px 0}
article{background:#f1f8f8;border:1px solid #c8dcde;border-radius:12px;padding:18px}
article:first-child{background:#fff8ef;border-color:#e2d4c4}article:first-child b{color:#8a470b}
section,footer,li{margin-top:16px;border-top:1px solid #c8dcde;padding-top:8px}
pre,li p{white-space:pre-wrap}ol{padding-left:20px}
@media screen and (max-width:640px){.pair{grid-template-columns:1fr}main,details{padding:16px}}
@page{size:A4;margin:14mm}
@media print{body,main{padding:0;background:white;margin:0;font-size:10pt}details{display:none}
article{padding:12px}h1{font-size:18pt}h2{font-size:13pt}}
"""


def render_report(data: dict) -> str:
    pair = choose_pair(data)
    rally = data.get("rally")
    scope = f'所选回合 {timecode(rally["start_ms"])} – {timecode(rally["end_ms"])}' if rally else "录像全段"
    if data.get("card"):
        scope = "逐拍卡 · 仅含本次选拍及其行动"
    provenance = data["provenance"]
    simulated = provenance.get("synthetic") or data.get("mode") == "simulated"
    source = short(provenance.get("source") or "未注明来源", 55)
    rights = short(provenance.get("rights") or "未注明授权范围", 55)
    title = short(data["match_name"], 45)
    body = "<p>暂无逐拍记录。可在下方查看时间点批注。</p>"
    if pair:
        left = shot_panel("争议拍", pair["source"], data["player_names"])
        right = shot_panel("对照拍", pair.get("comparison"), data["player_names"])
        why = "、".join(CRITERIA.get(key, key) for key in pair.get("reasons", [])) or "未指定对照条件"
        body = (f'<div class="pair">{left}{right}</div><p>对照依据 · {short(why, 110)}</p>'
                f'<section><h2>下场行动</h2>{action_panel(pair)}</section>')
    assumptions = tactics_panel(data, pair)
    notes = "".join(annotation_row(n) for n in data["annotations"])
    note_section = "" if data.get("card") else (
        f'<details open><summary>时间点与画面批注</summary><ol>{notes}</ol>{"暂无普通批注" if not notes else ""}</details>')
    details = "选拍记录 · 行动、战术假设与来源" if data.get("card") else "完整记录 · 逐拍、行动、战术假设、统计与来源"
    raw = escape(json.dumps(data, ensure_ascii=False, indent=2))
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · 搭档复盘卡</title><style>{STYLE}</style></head><body>
<main><header><b>CourtVision　/　搭档复盘卡</b><h1>{title}</h1>
<small>{"模拟视频 · " if simulated else ""}{scope} · {len(data["shots"])} 拍 · {len(data["annotations"])} 条批注</small></header>
{body}{f"<section>{assumptions}</section>" if assumptions else ""}
<footer><small>在原房间按录像时间或帧号回看。此卡不含录像，长文节选，全文见下方记录。</small>
<small>素材来源 {source} · {rights}</small>
<small>生成时间 {escape(data["generated_at"])} · 轨迹版本 {escape(data.get("revision_id") or "未发布")}</small></footer></main>
{note_section}
<details><summary>{details}</summary><pre>{raw}</pre></details>
</body></html>"""
