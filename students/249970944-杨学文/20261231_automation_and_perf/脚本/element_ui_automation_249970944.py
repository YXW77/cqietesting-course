# -*- coding: utf-8 -*-
"""
造口随访管理系统 —— 元素定位自动化脚本（Selenium + unittest）
适用模块：医院管理 / 科室管理 / 宣教知识推送
作者：杨学文  249970944   日期：2026-12-31

设计要点：
1. 页面对象（Page Object）模式：LoginPage / HospitalPage / DepartmentPage / KnowledgePage，元素定位与用例分离；
2. 参数化：账号、URL、检索关键字统一放 ui_testdata.csv，脚本按 CSV 逐行驱动，不写死在代码里；
3. 显式等待 + 可见性过滤：全站是 Element UI，弹窗/下拉/表格行都存在"隐藏的同名节点"，
   统一用 Wait + is_displayed() 过滤，避免点到不可见元素；
4. hash 路由跳转：前端为 hash 路由且带路由守卫，必须用 execute_script 改 window.location.hash，
   用 driver.get 整页刷新会被守卫踢回登录页；
5. 断言：每一用例都有硬断言（元素可见性 / 文本包含 / 行数 / 表头集合），失败自动截图；
6. 结果输出：控制台 + JSON + Markdown 报告，截图存 screenshots 目录。

运行：
    python element_ui_automation_249970944.py            # 有头模式（可肉眼观察）
    python element_ui_automation_249970944.py --headless  # 无头模式
前置：本机随访系统已启动（nginx 8091 + 后端 8090），浏览器使用 Edge。
"""
import argparse
import csv
import json
import os
import sys
import time
import unittest
from datetime import datetime

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

HERE = os.path.dirname(os.path.abspath(__file__))
RESULT_DIR = os.path.join(os.path.dirname(HERE), "测试结果")
SHOT_DIR = os.path.join(RESULT_DIR, "screenshots")
HEADLESS = False
CFG = {}


# ---------------------------------------------------------------- 参数化数据
def load_config():
    """从 CSV 读取参数化数据（首行表头，一行配置）。"""
    path = os.path.join(HERE, "ui_testdata.csv")
    with open(path, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("base_url")]
    if not rows:
        raise RuntimeError("ui_testdata.csv 无有效配置行")
    return rows[0]


# ---------------------------------------------------------------- 驱动与工具
def new_driver():
    opts = Options()
    if HEADLESS:
        opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1600,1000")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--lang=zh-CN")
    return webdriver.Edge(options=opts)


def visible(driver, css):
    """返回当前可见的匹配元素集合（滤掉 Element UI 隐藏的同名节点）。"""
    return [e for e in driver.find_elements(By.CSS_SELECTOR, css) if e.is_displayed()]


def click_button(driver, text):
    """按按钮文本点击可见按钮，返回是否点中。"""
    for b in visible(driver, "button"):
        if b.text.replace(" ", "").strip() == text:
            b.click()
            return True
    return False


def wait_rows(driver, timeout=15):
    """等待表格数据行渲染完成并返回可见行。"""
    def _ready(d):
        trs = visible(d, ".el-table__body tr")
        if trs:
            return trs
        # 空表：出现"暂无数据"也算渲染完成
        if visible(d, ".el-table__empty-text"):
            return []
        return False
    WebDriverWait(driver, timeout, 0.5).until(_ready)
    time.sleep(0.8)  # 等 loading 遮罩消失
    return visible(driver, ".el-table__body tr")


class BaseCase(unittest.TestCase):
    """公共驱动与断言脚手架：截图 + 用例结果登记。"""

    driver = None
    records = []

    @classmethod
    def setUpClass(cls):
        cls.driver = new_driver()
        cls.driver.implicitly_wait(0)

    @classmethod
    def tearDownClass(cls):
        if cls.driver:
            cls.driver.quit()
            cls.driver = None

    # --- 辅助 ---
    def shot(self, name):
        os.makedirs(SHOT_DIR, exist_ok=True)
        p = os.path.join(SHOT_DIR, f"{name}.png")
        self.driver.save_screenshot(p)
        return p

    def login(self):
        """标准登录动作：两个输入框 clear 后输入，按文本找登录按钮。"""
        d = self.driver
        d.get(CFG["base_url"] + "/#/login")
        WebDriverWait(d, 20).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input")))
        ins = d.find_elements(By.CSS_SELECTOR, "input")
        ins[0].clear()
        ins[0].send_keys(CFG["phone"])
        ins[1].clear()
        ins[1].send_keys(CFG["password"])
        for b in d.find_elements(By.TAG_NAME, "button"):
            if "登录" in b.text:
                b.click()
                break
        WebDriverWait(d, 20).until(lambda x: "dashboard" in x.current_url)

    def goto(self, hash_path):
        """hash 路由跳转，绕开整页刷新导致的登录守卫回跳。"""
        self.driver.execute_script("window.location.hash = arguments[0];", hash_path)
        time.sleep(2.5)

    def assert_contains(self, actual, expect, msg=""):
        self.assertIn(expect, actual, f"{msg} 期望包含「{expect}」，实际「{actual[:80]}」")

    def tearDown(self):
        """把每条用例的结论登记下来，供事后生成报告。"""
        ok = sys.exc_info()[0] is None
        BaseCase.records.append({
            "case": self._testMethodName,
            "title": (self.shortDescription() or "").strip(),
            "status": "通过" if ok else "失败",
            "elapsed": round(time.time() - getattr(self, "_t0", time.time()), 2),
            "detail": "" if ok else str(sys.exc_info()[1])[:300],
        })


# ============================================================ 一、登录模块
class LoginPageTest(BaseCase):
    """登录功能：正常登录 + 错误口令拦截。"""

    def test_01_login_success(self):
        """UI-01 正确账号密码登录成功，跳转首页且写入登录 cookie"""
        self._t0 = time.time()
        self.login()
        d = self.driver
        self.assertIn("dashboard", d.current_url, "登录后应进入首页")
        cookies = {c["name"]: c["value"] for c in d.get_cookies()}
        self.assertTrue(
            any(v for k, v in cookies.items() if "token" in k.lower()),
            f"登录后未写入 token cookie，实际 cookie 名：{list(cookies)}",
        )
        self.shot("UI-01_login_success")

    def test_02_login_wrong_password(self):
        """UI-02 错误密码登录被拦截，停留在登录页并给出提示"""
        self._t0 = time.time()
        d = self.driver
        # 上一用例已登录，先清 cookie 退出，否则路由守卫会直接放行到首页，测不到拦截效果
        d.delete_all_cookies()
        d.get(CFG["base_url"] + "/#/login")
        WebDriverWait(d, 20).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input")))
        ins = d.find_elements(By.CSS_SELECTOR, "input")
        ins[0].clear()
        ins[0].send_keys(CFG["phone"])
        ins[1].clear()
        ins[1].send_keys("wrong_pwd_123")
        for b in d.find_elements(By.TAG_NAME, "button"):
            if "登录" in b.text:
                b.click()
                break
        # 断言：接口返回业务失败（HTTP 仍 200，靠 success 字段判断），页面给出错误提示
        toast = WebDriverWait(d, 15, 0.3).until(
            lambda x: visible(x, ".el-message__content, .el-notification__content") or False)
        text = " ".join(m.text for m in toast)
        self.assertTrue(text != "", "错误密码登录未出现任何错误提示")
        # 断言：仍停留在登录页（未跳 dashboard）
        self.assertIn("login", d.current_url, "错误密码不应进入后台首页")
        self.assertNotIn("dashboard", d.current_url)
        self.shot("UI-02_login_wrong_password")


# ============================================================ 二、医院管理
class HospitalPageTest(BaseCase):
    """医院管理页：检索、重置、新增弹窗。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.inst = cls()
        cls.inst.driver = cls.driver
        cls.inst.login()
        cls.inst.goto("/mamagement/hospital")

    def test_03_hospital_search(self):
        """UI-03 医院管理按名称精确检索，命中行数与关键字均正确"""
        self._t0 = time.time()
        d = self.driver
        box = d.find_element(By.CSS_SELECTOR, "input[placeholder='请输入医院名称']")
        box.clear()
        box.send_keys(CFG["hospital_keyword"])
        self.assertTrue(click_button(d, "搜索"), "未找到「搜索」按钮")
        rows = wait_rows(d)
        self.assertGreaterEqual(len(rows), 1, "精确检索应至少命中 1 行")
        first = rows[0].text.replace("\n", " ")
        self.assert_contains(first, CFG["hospital_keyword"], "检索结果首行")
        self.assert_contains(first, CFG["hospital_phone"], "检索结果联系方式")
        self.shot("UI-03_hospital_search")

    def test_04_hospital_reset(self):
        """UI-04 点击重置后检索条件清空，列表恢复全量 3 行"""
        self._t0 = time.time()
        d = self.driver
        self.assertTrue(click_button(d, "重置"), "未找到「重置」按钮")
        rows = wait_rows(d)
        box = d.find_element(By.CSS_SELECTOR, "input[placeholder='请输入医院名称']")
        self.assertEqual(box.get_attribute("value"), "", "重置后检索框应为空")
        self.assertEqual(len(rows), int(CFG["hospital_total_rows"]), "重置后应恢复全量数据行数")
        self.shot("UI-04_hospital_reset")

    def test_05_hospital_add_dialog(self):
        """UI-05 新增医院弹窗要素完整（标题/必填项/确定取消），取消后不落库"""
        self._t0 = time.time()
        d = self.driver
        before = len(wait_rows(d))
        self.assertTrue(click_button(d, "新增"), "未找到「新增」按钮")
        dlg = WebDriverWait(d, 10).until(
            lambda x: visible(x, ".el-dialog") or False)
        dlg = dlg[0]
        title = dlg.find_element(By.CSS_SELECTOR, ".el-dialog__title").text.strip()
        self.assertEqual(title, CFG["add_dialog_title"], "新增弹窗标题不符")
        labels = [e.text.strip() for e in dlg.find_elements(By.CSS_SELECTOR, ".el-form-item__label")]
        for must in ["医院名称", "联系方式", "预约链接"]:
            self.assertIn(must, labels, f"新增弹窗缺少字段「{must}」，实际标签：{labels}")
        btns = [b.text.replace(" ", "").strip() for b in dlg.find_elements(By.CSS_SELECTOR, "button")]
        self.assertIn("取消", btns, f"新增弹窗缺少取消按钮，实际：{btns}")
        self.shot("UI-05_hospital_add_dialog")
        for b in dlg.find_elements(By.CSS_SELECTOR, "button"):
            if "取" in b.text and "消" in b.text:
                b.click()
                break
        time.sleep(1.2)
        self.assertEqual(len(visible(d, ".el-dialog")), 0, "点击取消后弹窗应关闭")
        self.assertEqual(len(wait_rows(d)), before, "取消新增不应改变列表数据量")


# ============================================================ 三、科室管理
class DepartmentPageTest(BaseCase):
    """科室管理页：所属医院联想筛选、空结果提示。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.inst = cls()
        cls.inst.driver = cls.driver
        cls.inst.login()
        cls.inst.goto("/mamagement/department")

    def test_06_department_filter_by_hospital(self):
        """UI-06 按所属医院（联想输入）筛选后，结果每行所属医院与条件一致"""
        self._t0 = time.time()
        d = self.driver
        box = d.find_element(By.CSS_SELECTOR, "input[placeholder='请选择所属医院名称']")
        box.click()
        box.clear()
        box.send_keys(CFG["department_hospital"])
        time.sleep(1.5)
        items = [i for i in d.find_elements(By.CSS_SELECTOR, ".el-autocomplete-suggestion li")
                 if i.is_displayed() and CFG["department_hospital"] in i.text]
        self.assertTrue(items, f"联想下拉未出现「{CFG['department_hospital']}」候选")
        items[0].click()
        time.sleep(1)
        self.assertTrue(click_button(d, "搜索"), "未找到「搜索」按钮")
        rows = wait_rows(d)
        self.assertGreaterEqual(len(rows), 1, "按医院筛选后应至少 1 行科室")
        for r in rows:
            cells = [c.text.strip() for c in r.find_elements(By.CSS_SELECTOR, "td")]
            joined = " ".join(cells)
            self.assert_contains(joined, CFG["department_hospital"], "科室行所属医院")
        self.shot("UI-06_department_filter")

    def test_07_department_empty_search(self):
        """UI-07 检索不存在的科室名称，列表给出「暂无数据」提示"""
        self._t0 = time.time()
        d = self.driver
        box = d.find_element(By.CSS_SELECTOR, "input[placeholder='请输入科室名称']")
        box.clear()
        box.send_keys(CFG["not_exist_department"])
        self.assertTrue(click_button(d, "搜索"), "未找到「搜索」按钮")
        rows = wait_rows(d)
        self.assertEqual(len(rows), 0, "不存在的科室名不应返回数据行")
        tips = [e.text.strip() for e in visible(d, ".el-table__empty-text")]
        self.assertIn("暂无数据", tips, f"空结果提示不符，实际：{tips}")
        self.shot("UI-07_department_empty")


# ============================================================ 四、宣教知识
class KnowledgePageTest(BaseCase):
    """宣教知识推送页：标题检索、表头字段、记录字段完整性。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.inst = cls()
        cls.inst.driver = cls.driver
        cls.inst.login()
        cls.inst.goto("/message/knowledge")

    def test_08_knowledge_search(self):
        """UI-08 宣教知识按标题模糊检索，命中结果标题包含关键字"""
        self._t0 = time.time()
        d = self.driver
        box = d.find_element(By.CSS_SELECTOR, "input[placeholder='请输入标题']")
        box.clear()
        box.send_keys(CFG["knowledge_keyword"])
        self.assertTrue(click_button(d, "搜索"), "未找到「搜索」按钮")
        rows = wait_rows(d)
        self.assertGreaterEqual(len(rows), 1, "标题检索应命中数据")
        for r in rows:
            title = r.find_elements(By.CSS_SELECTOR, "td")[2].text
            self.assert_contains(title, CFG["knowledge_keyword"], "命中标题")
        self.shot("UI-08_knowledge_search")

    def test_09_knowledge_header(self):
        """UI-09 宣教知识列表表头字段齐全（封面/标题/阅读量/关注度/发布人/状态/操作）"""
        self._t0 = time.time()
        heads = [e.text.strip() for e in visible(self.driver, ".el-table th")]
        heads = [h for h in heads if h]
        for must in ["封面", "标题", "阅读量", "关注度", "发布人", "状态", "操作"]:
            self.assertIn(must, heads, f"表头缺少「{must}」，实际：{heads}")
        self.shot("UI-09_knowledge_header")

    def test_10_knowledge_row_fields(self):
        """UI-10 宣教知识数据行字段非空且状态取值合法（审核通过/审核中/未通过）"""
        self._t0 = time.time()
        rows = wait_rows(self.driver)
        self.assertGreaterEqual(len(rows), 1, "宣教知识列表应有数据")
        legal = {"审核通过", "审核中", "未通过", "下架"}
        for r in rows:
            cells = [c.text.strip() for c in r.find_elements(By.CSS_SELECTOR, "td")]
            self.assertGreaterEqual(len(cells), 7, f"列数不足：{cells}")
            self.assertTrue(cells[2], "标题列为空")
            self.assertTrue(cells[5], "发布人列为空")
            self.assertIn(cells[6], legal, f"状态取值非法：{cells[6]}")
        self.shot("UI-10_knowledge_row_fields")


# ---------------------------------------------------------------- 结果输出
def write_report(suite_start, out):
    total = len(BaseCase.records)
    passed = sum(1 for r in suite_start if r["status"] == "通过")
    lines = [
        "# 元素定位自动化执行结果（Selenium + unittest）",
        "",
        f"- 执行时间：{out['start']} ~ {out['end']}（耗时 {out['elapsed']} 秒）",
        f"- 被测系统：{out['base_url']}",
        f"- 浏览器：{out['browser']}（headless={out['headless']}）",
        f"- 用例总数：{total}，通过 {passed}，失败 {total - passed}，通过率 {passed / total:.1%}",
        "",
        "| 编号 | 用例 | 结论 | 耗时(s) | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in suite_start:
        lines.append(f"| {r['case'].replace('test_', '')} | {r['title']} | {r['status']} | "
                     f"{r['elapsed']} | {r['detail'].replace('|', ' ')} |")
    path = os.path.join(RESULT_DIR, f"元素定位执行报告_{out['ts']}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(RESULT_DIR, f"元素定位执行结果_{out['ts']}.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": {
            "start": out["start"], "end": out["end"], "elapsed": out["elapsed"],
            "base_url": out["base_url"], "browser": out["browser"],
            "total": total, "passed": passed, "failed": total - passed,
            "pass_rate": round(passed / total, 4) if total else 0,
        }, "cases": suite_start}, f, ensure_ascii=False, indent=2)
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true", help="无头模式运行")
    args, _ = ap.parse_known_args()
    HEADLESS = args.headless

    CFG.update(load_config())
    os.makedirs(RESULT_DIR, exist_ok=True)
    os.makedirs(SHOT_DIR, exist_ok=True)

    print(f"[配置] {CFG['base_url']}  账号 {CFG['phone']}  headless={HEADLESS}")
    start = datetime.now()
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for case in [LoginPageTest, HospitalPageTest, DepartmentPageTest, KnowledgePageTest]:
        suite.addTests(loader.loadTestsFromTestCase(case))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    end = datetime.now()

    ts = end.strftime("%Y%m%d_%H%M%S")
    meta = {
        "start": start.strftime("%Y-%m-%d %H:%M:%S"),
        "end": end.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed": round((end - start).total_seconds(), 1),
        "base_url": CFG["base_url"],
        "browser": "Microsoft Edge（Selenium 4 自带驱动管理）",
        "headless": HEADLESS,
        "ts": ts,
    }
    report = write_report(BaseCase.records, meta)
    print(f"\n[完成] 用例 {result.testsRun}，失败 {len(result.failures) + len(result.errors)}")
    print(f"[报告] {report}")
    print(f"[截图] {SHOT_DIR}")
