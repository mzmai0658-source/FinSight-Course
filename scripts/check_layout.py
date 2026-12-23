"""Authenticated viewport and PNG/SVG tests. Keep screenshots local."""

from playwright.sync_api import sync_playwright
from dotenv import dotenv_values
from pathlib import Path
import json, sys


def selected(batch):
    if not batch.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Invalid group")
    return {
        item["suite"]: item
        for item in json.loads(
            Path("results/batches", batch + ".json").read_text("utf8")
        )
    }


batch = selected(sys.argv[1] if len(sys.argv) > 1 else "v31")
original = selected(sys.argv[2] if len(sys.argv) > 2 else "v30")
suites = {
    "问答对比": "qa",
    "多轮记忆": "memory",
    "意图分类": "intent",
    "检索实验": "retrieval",
    "核验消融": "ablation-independent",
}


env = dotenv_values(".env")
BASE = "http://127.0.0.1:" + str(int(env.get("COURSE_UI_PORT") or 5210))
REPORT = Path(".runtime/public" if env.get("PUBLIC_INSTALL_ID") else "results")
out = Path(".runtime/views")
out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:130]))
    page.on(
        "response",
        lambda x: (
            errors.append([x.status, x.url.split("?")[0].split("/")[-1]])
            if x.status >= 400
            else None
        ),
    )
    visits = []

    def check(name):
        page.wait_for_timeout(650)
        v = page.evaluate(
            """()=>({width:innerWidth,overflow:document.body.scrollWidth-innerWidth,blank:document.body.innerText.length<25,clippedCharts:[...document.querySelectorAll('canvas,.echarts svg')].filter(x=>x.getBoundingClientRect().right>innerWidth+1).length})"""
        )
        visits.append(dict(name=name, **v))
        page.screenshot(path=str(out / f"{name}-{v['width']}.png"))
        print(name, v, flush=True)

    sizes = [(1920, 1080), (1366, 768), (1280, 720), (768, 1024), (390, 844)]
    for name in [
        "login",
        "market",
        "company",
        "reports",
        "admin",
        "experiments",
        "workspace",
    ]:
        page.goto(
            BASE + "/" + ("market/601668" if name == "company" else name),
            wait_until="networkidle",
            timeout=50000,
        )
        if name == "workspace":
            session = page.locator(".ws__session-title").filter(has_text="顺丰")
            if session.count():
                session.first.click()
            page.get_by_text("实验模式", exact=True).first.click()
            page.wait_for_timeout(800)
        for w, h in sizes:
            page.set_viewport_size({"width": w, "height": h})
            check(name)
            if name == "company":
                page.locator(".charts").scroll_into_view_if_needed()
                page.screenshot(path=str(out / f"trends-{w}.png"))
                page.evaluate("window.scrollTo(0,0)")
        page.set_viewport_size({"width": 1366, "height": 768})
        if name == "login":
            auth = page.request.post(
                env["VITE_API_BASE_URL"] + "/api/auth/admin/login",
                data={
                    "username": env["ADMIN_USERNAME"],
                    "password": env["ADMIN_PASSWORD"],
                },
            ).json()["data"]
            page.evaluate(
                "(auth)=>localStorage.setItem('finsight-auth',JSON.stringify(auth))",
                auth,
            )
        if name == "experiments":
            for cat, chart in [
                ("问答对比", "分组柱状图"),
                ("问答对比", "能力雷达图"),
                ("问答对比", "成本散点图"),
                ("问答对比", "错误堆叠图"),
                ("意图分类", "训练曲线"),
                ("多轮记忆", "逐轮折线图"),
                ("检索实验", "题型热力图"),
                ("意图分类", "BERT 混淆矩阵"),
                ("核验消融", "耗时箱线图"),
            ]:
                parent = (
                    "智能体实验"
                    if cat in ("问答对比", "多轮记忆")
                    else "深度学习"
                    if cat == "意图分类"
                    else "检索与核验"
                )
                page.locator(".lab .main-nav").get_by_text(parent, exact=True).click()
                page.locator(".lab .sub-nav").get_by_text(cat, exact=True).click()
                current = batch[suites[cat]]
                page.get_by_label("实验批次").select_option(
                    current["id"], timeout=15000
                )
                page.wait_for_timeout(550)
                if cat == "问答对比":
                    page.get_by_label("选择同题").wait_for(timeout=15000)
                    if chart == "分组柱状图":
                        page.get_by_text(
                            "优化前后对比 · 同一冻结题库", exact=True
                        ).click()
                        page.get_by_label("参照批次").select_option(
                            original["qa"]["id"]
                        )
                        page.get_by_text("对比本批次", exact=True).click()
                        page.get_by_text(
                            f"已匹配 {current['total']} 条", exact=False
                        ).wait_for(timeout=15000)
                        for w, h in sizes:
                            page.set_viewport_size({"width": w, "height": h})
                            check("paired")
                        page.set_viewport_size({"width": 1366, "height": 768})
                        page.get_by_text(
                            "优化前后对比 · 同一冻结题库", exact=True
                        ).click()
                page.get_by_label("图表类型").select_option(label=chart, timeout=10000)
                check(chart)
                assert page.get_by_text("导出 SVG", exact=True).is_enabled(), chart
                if page.get_by_text("导出 SVG", exact=True).is_enabled():
                    for ext in ["SVG", "PNG"]:
                        with page.expect_download(timeout=8000) as download:
                            page.get_by_text("导出 " + ext, exact=True).click()
                        assert download.value.suggested_filename.startswith(
                            current["id"] + "-"
                        )
                        target = (REPORT / "charts-v31")
                        target.mkdir(exist_ok=True)
                        download.value.save_as(
                            target / download.value.suggested_filename
                        )
                page.set_viewport_size({"width": 390, "height": 844})
                check(chart)
                page.set_viewport_size({"width": 1366, "height": 768})
    (REPORT / "layout-v31.json").write_text(
        json.dumps(dict(visits=visits, errors=errors), ensure_ascii=False, indent=2),
        "utf8",
    )
    print("errors", errors)
    browser.close()
    if errors or any(
        v["blank"] or v["overflow"] > 1 or v["clippedCharts"] for v in visits
    ):
        raise SystemExit("Browser checks failed. See results/layout-v31.json.")
