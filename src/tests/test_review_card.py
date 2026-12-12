"""Synthetic offline report fixtures. No footage or browser credentials needed."""
import json
from copy import deepcopy
from html import unescape
from unittest import TestCase

from src.apps.server.review_card import render_report


def shot(key, rally, t, outcome, *, zone="mid-left", team="A"):
    position = dict(player_id="p", team="B", zone=zone, zone_source="manual" if zone else None)
    return dict(id=key, rev=2, frame_id=f"clip:{t}", frame_index=t, t_ms=t * 40, pts=t + 500,
                time_base_num=1, time_base_den=25, rally_id=rally, near_team="B", hitting_team="B",
                hitter_id="p", hitter_confirmed=True, positions=[position], outcome=outcome,
                outcome_team=team, note="回看 " + key, adjustment="", actions=[])


def report(*shots):
    return dict(match_name="模拟双打", player_names={"p": "小碧"}, media_id="video", branch=None,
                tactics=None, shots=list(shots), annotations=[], card=None, rally=None,
                generated_at="2026-12-12T00:00:00+00:00", provenance={"synthetic": True}, mode=None)


class ReviewCardTest(TestCase):
    def test_default_comparison_uses_actual_similarity_and_outcome_owner(self):
        loss = shot("loss", "opening", 0, "lost")
        loss["actions"] = [dict(text="守中间", actor_id="teammate-1", rev=1),
                           dict(text="封直线", actor_id="teammate-2", rev=3)]
        data = report(shot("unknown", "first", 2, None), loss,
                      shot("same", "opening", 1, "saved"), shot("opponent", "other", 3, "saved", team="B"),
                      shot("save", "return", 74, "saved"))
        before = deepcopy(data)
        page = render_report(data)
        self.assertEqual(data, before)
        card = page.split("<details", 1)[0]
        for text in ("搭档复盘卡", "模拟", "回看 loss", "A 队丢分", "回看 save", "A 队成功救回",
                     "00:02.960", "第 75 帧", "PTS 574", "均由 B 队击球", "击球者均位于中场",
                     "小碧", "人工分区", "守中间", "封直线", "v3"):
            self.assertIn(text, card)
        self.assertNotIn("回看 same", card)
        self.assertNotIn("回看 opponent", card)
        self.assertIn("@media print", page)

    def test_explicit_pair_and_unavailable_or_absent_evidence(self):
        source = shot("pending", "first", 1, None, zone=None)
        target = shot("candidate", "second", 8, "saved")
        data = report(source, target)
        self.assertIn("证据不足", render_report(data))
        data["card"] = dict(source=source, comparison=target, reasons=["均由 B 队击球"])
        card = render_report(data).split("<details", 1)[0]
        self.assertIn("回看 candidate", card)
        self.assertIn("均由 B 队击球", card)
        self.assertNotIn("击球者均位于", card)
        self.assertIn("暂无个人行动", card)
        self.assertIn("暂无逐拍记录", render_report(report()))

    def test_segmented_frame_and_only_one_member_action(self):
        source = shot("piece", "first", 102, "lost")
        source["source_ref"] = {"original": dict(file="片段.mp4", frame_index=2, relative_ms=81,
                                                pts=31, time_base_num=1, time_base_den=300)}
        source["actions"] = [dict(actor_id="player", rev=1, text="守后场")]
        data = report(source)
        data["provenance"].update(source="手动测试", rights="仅供本地复核")
        card = render_report(data).split("<details", 1)[0]
        for text in ("第 103 帧", "片段.mp4", "第 3 帧", "PTS 31", "守后场", "仅一位成员",
                     "手动测试", "仅供本地复核"):
            self.assertIn(text, card)

    def test_offline_full_report_preserves_versions_and_neutralizes_user_markup(self):
        attack = '</pre><script>alert("XSS")</script><img src="//example.org">'
        data = report(shot("s", "only", 1, "lost"))
        data["match_name"] = data["shots"][0]["note"] = attack
        data["annotations"] = [dict(text="原点 " + attack, actor_id="a", rev=5, pixel_norm=[0, .5],
                                    t_ms=0, frame_index=0, frame_id="clip:0", pts=500,
                                    time_base_num=1, time_base_den=25),
                               dict(text="历史文字", actor_id="b", rev=2, t_ms=40, pixel_norm=None,
                                    frame_link="time_only")]
        page = render_report(data)
        for text in ("default-src 'none'", "画面", "第 1 帧", "00:00.000", "v5", "历史文字",
                     "仅记录时间", "原点 &lt;"):
            self.assertIn(text, page)
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertEqual(json.loads(unescape(page.split("<pre>")[1].split("</pre>")[0])), data)

    def test_distinguish_hypotheses_and_same_frame_differences(self):
        data = report(shot("s", "only", 1, "lost"))
        data["revision_id"] = "newest"
        data["branch"] = dict(id="b", rev=4, shot_ref="s", shot_frame_id="clip:1", t_ms=40,
                              reference_revision="confirmed", half="near", speed_m_s=3, window_s=1)
        data["tactics"] = dict(team="B", near_team="B", actual_count=2, proposed_count=2,
                               actual={"union": .63}, assumption={"union": .8},
                               difference={"gained": .23, "lost": .06, "overlap": .17})
        card = render_report(data).split("<details", 1)[0]
        for text in ("假设", "v4", "新增 23.0%", "让出 6.0%", "重叠 17.0%", "方案参考版本 confirmed",
                     "轨迹版本 newest"):
            self.assertIn(text, card)
        data["branch"]["shot_frame_id"] = "clip:0"
        data["branch"]["t_ms"] = 0
        card = render_report(data).split("<details", 1)[0]
        self.assertNotIn("新增 23.0%", card)
        self.assertIn("方案原始帧", card)
        data["tactics"].update(difference=None, actual=None, actual_count=0)
        data["branch"].update(shot_frame_id="clip:1", t_ms=40, reference_revision=None)
        card = render_report(data).split("<details", 1)[0]
        self.assertIn("纯战术", card)
        self.assertNotIn("m/s", card)
