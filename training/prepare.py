"""Generate provisional silver labels. Related variants stay together."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text("utf8"))


LABELS = [
    "基础查询",
    "比较排名",
    "数值计算",
    "趋势分析",
    "原文检索",
    "经营分析",
    "财务概念",
]
patterns = [
    "查一下{c}{y}年报的{m}|{c}在{y}年的{m}有多少|给我{c}{y}年度合并口径的{m}|想知道{c}{y}年的{m}，用万元|只列{c}在{y}年的{m}|{c}披露的{y}年{m}是多少钱|列示{c}{y}年的{m}，保留两位|从年报里查{c}{y}年的{m}|{y}财年，{c}的{m}数值是多少|{c}{y}年报合并{m}是多少亿元|麻烦告诉我{c}{y}年的{m}|{c}在{y}年实现了多少{m}|我需要{c}{y}年的{m}数据|按表格给出{c}{y}年的{m}|{y}年{c}的{m}有没有具体数字|找找{c}报表上的{y}年{m}|{c}{y}年的{m}达到多少|只回答{c}的{y}年度{m}金额|了解一下{c}{y}年{m}情况，直接报数|{c}最近披露的{m}数额能告诉我吗",
    "{c}和{b}的{m}谁高|按{y}年的{m}从高往低排公司|给出{m}最少的三家|{c}的{m}有没有超过{b}|哪家企业的{m}领先|对比{c}和{b}在{y}年的{m}|把{m}排到前五的公司列出来|在{c}与{b}之间选{m}更多的一家|按{m}给{c}和{b}排个名次|{b}和{c}哪家的{m}较低|筛选{y}年{m}最高的企业|{c}按{m}在库内排到第几|{b}的{m}比{c}更大吗|{y}年{m}冠军是哪家|哪两家企业{m}垫底|{c}的{m}跟同行相比排名怎样|把所有企业按{m}升序列出来|根据{m}给企业做个排行榜|{c}与{b}在{m}方面孰高孰低|{m}谁居首位",
    "算出{c}的{m}比上年多了多少钱|{c}和{b}的{m}合计多少|用{c}的{m}减去{b}的|{c}{y}年的{m}增长率是多少|把{c}的{m}从元换算成万元|求{c}近三年{m}的均值|{b}的{m}相当于{c}的几倍|两家企业的{m}差值为多少|{y}年{c}{m}同比增幅有多大|计算{c}本期{m}与上期的比值|把{c}和{b}的{m}加在一起|{c}这三年累计{m}是多少|算一下{m}同比下降的百分比|{c}和{b}相差多少{m}|请计算{c}的{m}占两家之和的比例|{c}的{m}折合多少亿元|帮我算{c}年均{m}|请用{c}两年的{m}做减法|{c}{m}变动金额怎么算出来是多少|以{b}为基数计算{c}的{m}相对增幅",
    "画{c}最近三年的{m}折线图|展示{c}历年{m}变化趋势|我想看{c}的{m}走势图|按时间把{c}的{m}画成曲线|给{c}的{m}做个年度可视化|{c}这几年{m}的轨迹怎么样|从2023到2025年绘制{m}图|{c}的{m}是否逐年走高|观察{c}的{m}走势|生成{c}历年{m}柱状图|{c}三年{m}的演变如何|把{c}各年{m}按年度做成图表|{c}的{m}是一直上升还是波动|看一下{c}的{m}历史曲线|我想直观看各年{m}起伏|{c}的{m}连续多年怎么变的|用图形表现最近三期{m}|按先后顺序画出{m}的变化|历年{m}的波动方向是什么|把年度{m}放进同一张趋势图",
    "{c}的{m}在哪一页|找出{c}的{m}对应的原表行|引用关于{m}的原文|{c}年度报告中{m}的出处是哪里|定位到披露{m}的页码|给我看{c}{m}的原始证据|打开{c}的{m}所在的财报页|摘录{m}对应的整行数据|{m}的原始单元格是什么|我想核对{c}的{m}来源|把{m}对应的报告句子抄出来|{m}在PDF哪一页|查一下{m}的原文位置|只给出{c}披露{m}的引用|请提供关于{m}的财报截图位置|{m}的出处可追溯到哪张报表|年报里和{m}有关的段落在哪|核实{m}对应的页和行|找{c}的{m}证据链接|哪一段披露了{m}",
    "{c}的{m}为什么增加|哪些因素推动了{c}的{m}|{c}的{m}下滑背后的原因|解释{c}的{m}波动|管理层如何解释{m}的变化|分析{c}的{m}增长动力|{m}变化与行业环境有关吗|{c}的{m}受哪些经营因素影响|导致{m}下降的主要因素有哪些|{c}的{m}变动主要系什么|为何{c}的{m}低于同期|{m}改善的原因是什么|请归纳{c}的{m}变动原因|从经营角度解释{m}同比变化|{c}靠什么带动{m}提升|成本变化会如何影响{c}的{m}|是什么造成{c}的{m}起伏|结合年报解释{m}变化的驱动因素|哪些业务影响了{c}的{m}表现|公司怎么说明{m}下滑",
    "什么叫{m}|请解释{m}的定义|{m}是什么意思|如何理解财务指标{m}|{m}通常代表什么|介绍一下{m}的财务含义|我不理解{m}这个词|{m}的概念怎么界定|给初学者讲讲{m}|能否说明{m}是指什么|{m}在会计上如何定义|{m}反映了什么|{m}具体包含哪些内容|{m}说的是什么|请通俗描述{m}|从财务报表角度看{m}有何意义|怎么向别人介绍{m}|{m}这个术语如何解释|我想弄懂{m}的含义|在财务分析里{m}指的是什么",
]


def main():
    names = [
        x["company"] for x in load("config/cloud_upload120_cohort.json")["companies"]
    ]
    items = load("eval/cloud_upload200_cases.json")["cases"]
    lookup = ["查数", "公司排名", "计算比较", "图表", None, "原因与原文", None]
    metrics = [
        "营业收入",
        "归母净利润",
        "总资产",
        "经营现金流",
        "营业成本",
        "销售费用",
        "研发费用",
        "负债合计",
        "应收账款",
        "净利润",
        "货币资金",
        "营业利润",
        "所有者权益",
        "管理费用",
        "投资收益",
        "营业外收入",
        "利润总额",
        "存货",
        "现金及现金等价物",
        "固定资产",
    ]
    rows = []
    known = set()
    frozen = {
        x["question"]
        for f in ["qa", "memory", "multi", "route"]
        for x in load("datasets/" + f + ".json")
    }
    for k, line in enumerate(patterns):
        templates = line.split("|")
        assert len(templates) == 20
        samples = [
            x["question"]
            for x in items
            if x["category"] == lookup[k] and not x.get("group")
        ]
        for f, template in enumerate(templates):
            for n in range(10):
                source = "template"
                if f == 0 and n < len(samples):
                    q = samples[n]
                    source = "existing"
                else:
                    q = template.format(
                        c=names[n],
                        b=names[(n + 3) % 10],
                        m=metrics[(n + f) % 20],
                        y=2023 + n % 3,
                    )
                assert q not in known and q not in frozen, q
                known.add(q)
                rows.append(
                    dict(
                        id=f"i{k}-{f:02d}-{n}",
                        question=q,
                        label=k,
                        category=LABELS[k],
                        family=f"{k}-{f:02d}",
                        source=source,
                        review="pending",
                        split="train" if f < 14 else "validation" if f < 17 else "test",
                    )
                )
    path = ROOT / "datasets/intent-all.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf8")
    evalset = [
        dict(
            id=r["id"], question=r["question"], category=r["category"], label=r["label"]
        )
        for r in rows
        if r["split"] == "test"
    ]
    (ROOT / "datasets/intent.json").write_text(
        json.dumps(evalset, ensure_ascii=False, indent=1), "utf8"
    )
    print(len(rows), len(evalset), sum(x["source"] == "existing" for x in rows))


if __name__ == "__main__":
    main()
