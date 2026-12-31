# -*- coding: utf-8 -*-
"""
造口访问系统 TC-PT-001 ~ TC-PT-010 接口/性能用例 Python 执行器
作者：249970944 杨学文

用法：
    pip install requests
    python run_perf_cases.py                      # 功能用例 + 15 秒性能冒烟
    python run_perf_cases.py --perf-duration 300  # 按用例要求正式压测：20 并发持续 5 分钟
    python run_perf_cases.py --base-url http://127.0.0.1:8090

说明：
    1. 课程接口文档写的是 8080；本机实际后端端口为 8090（8080 是禅道），可用 --base-url 调整。
    2. 业务失败时 HTTP 仍可能是 200，所以按 success/code/message/data 判定。
    3. 性能用例实际持续不足 300 秒时只算“冒烟实测”，不能等同于 5 分钟稳定性结论。
    4. 本脚本只生成独立执行报告，不回写 PyCharm 插件的 .testcases.json
       （插件用例状态与签名由插件/课程校验脚本管理）。
"""

import argparse
import json
import math
import os
import sys
import threading
import time
from datetime import datetime

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PHONE = "15088889999"
PASSWORD = "123456"
LOGIN_TYPE = "010002"

# 性能阈值（课程口径）
THRESHOLD = {
    "login": {"p95": 1000, "tps": 20},
    "ddlist": {"p95": 500, "tps": 50},
}


class Runner:
    def __init__(self, base_url, users, duration):
        self.base = base_url.rstrip("/")
        self.users = users
        self.duration = duration
        self.headers = {"Content-Type": "application/json"}
        self.results = []
        self.token = None

    # ---------- 基础请求 ----------
    def post(self, path, body=None, headers=None, timeout=15):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        return requests.post(self.base + path, json=body, headers=h, timeout=timeout)

    def get(self, path, headers=None, timeout=15):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        return requests.get(self.base + path, headers=h, timeout=timeout)

    def login(self, password=PASSWORD, phone=PHONE, login_type=LOGIN_TYPE):
        return self.post("/baseUserInfo/login", {
            "loginType": login_type,
            "phoneNumber": phone,
            "password": password,
        })

    def record(self, cid, title, passed, actual, metrics=None, note=""):
        status = "通过" if passed else "失败"
        self.results.append({
            "id": cid, "title": title, "status": status,
            "actual": actual, "metrics": metrics or {}, "note": note,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        print("[%s] %s %s" % (status, cid, title))
        print("       实际：%s" % actual)
        if metrics:
            print("       指标：%s" % json.dumps(metrics, ensure_ascii=False))
        if note:
            print("       备注：%s" % note)

    # ---------- 功能用例 TC-PT-001 ~ 008 ----------
    def tc001(self):
        r = self.get("/noauth/ddlist")
        b = r.json()
        data = b.get("data")
        names = [str(x.get("name", "")) for x in data] if isinstance(data, list) else []
        has_hospital = any("重庆医科大学附属第一医院" in n for n in names)
        fields_ok = all(("id" in x and "name" in x) for x in data) if isinstance(data, list) else False
        ok = (r.status_code == 200 and b.get("success") is True and b.get("code") == "SUCCESS"
              and isinstance(data, list) and len(data) > 0 and has_hospital and fields_ok)
        self.record("TC-PT-001", "医院下拉列表-正常调用", ok,
                    "HTTP %s, code=%s, 医院数量=%s, 含重医附一院=%s, 每项含id/name=%s"
                    % (r.status_code, b.get("code"),
                       len(data) if isinstance(data, list) else "非数组", has_hospital, fields_ok))

    def tc002(self):
        r = self.login()
        b = r.json()
        d = b.get("data") or {}
        self.token = d.get("token")
        ok = (r.status_code == 200 and b.get("success") is True and b.get("code") == "SUCCESS"
              and bool(self.token) and str(d.get("userId")) == "1" and str(d.get("role")) == "005888")
        self.record("TC-PT-002", "手机号登录-正常调用", ok,
                    "HTTP %s, code=%s, message=%s, userId=%s, role=%s, token非空=%s"
                    % (r.status_code, b.get("code"), b.get("message"),
                       d.get("userId"), d.get("role"), bool(self.token)))

    def tc003(self):
        if not self.token:
            self.record("TC-PT-003", "用户信息查询-正常调用", False, "未取得 token（TC-PT-002 未通过）")
            return
        r = self.get("/baseUserInfo/getMyInfo", {"Authorization": self.token})
        b = r.json()
        d = b.get("data") or {}
        # 用例预期 headUrl 非空；若实际为 null，按真实结果记失败/数据不一致，不擅自改预期
        ok = (r.status_code == 200 and b.get("success") is True and b.get("code") == "SUCCESS"
              and d.get("name") == "admin" and str(d.get("userId")) == "1" and bool(d.get("headUrl")))
        note = "" if ok else "headUrl=%r 与文档“非空 / upload/header1.jpg”不一致，建议核对数据或提缺陷" % d.get("headUrl")
        self.record("TC-PT-003", "用户信息查询-正常调用", ok,
                    "HTTP %s, code=%s, name=%s, userId=%s, headUrl=%r"
                    % (r.status_code, b.get("code"), d.get("name"), d.get("userId"), d.get("headUrl")),
                    note=note)

    def tc004(self):
        r = self.get("/baseUserInfo/getMyInfo")
        b = r.json()
        ok = (r.status_code == 200 and b.get("success") is False and b.get("code") == "LOGIN_ERROR"
              and "token为空" in b.get("message", "") and not b.get("data"))
        self.record("TC-PT-004", "用户信息查询-未携带 token", ok,
                    "HTTP %s, code=%s, message=%s, data=%s"
                    % (r.status_code, b.get("code"), b.get("message"), b.get("data")))

    def tc005(self):
        r = self.get("/baseUserInfo/getMyInfo", {"Authorization": "invalid.token.here"})
        b = r.json()
        ok = (r.status_code == 200 and b.get("success") is False and b.get("code") == "LOGIN_ERROR"
              and "token失效" in b.get("message", "") and not b.get("data"))
        self.record("TC-PT-005", "用户信息查询-无效 token", ok,
                    "HTTP %s, code=%s, message=%s, data=%s"
                    % (r.status_code, b.get("code"), b.get("message"), b.get("data")))

    def tc006(self):
        r = self.post("/baseUserInfo/login", {"loginType": LOGIN_TYPE, "phoneNumber": PHONE})
        b = r.json()
        ok = (r.status_code == 200 and b.get("success") is False and b.get("code") == "BUSINESS_ERROR"
              and "密码不能为空" in b.get("message", "") and not (b.get("data") or {}).get("token"))
        self.record("TC-PT-006", "手机号登录-缺少密码", ok,
                    "HTTP %s, code=%s, message=%s" % (r.status_code, b.get("code"), b.get("message")))

    def tc007(self):
        r = self.login(password="000000")
        b = r.json()
        ok = (r.status_code == 200 and b.get("success") is False and b.get("code") == "BUSINESS_ERROR"
              and "密码错误" in b.get("message", "") and not (b.get("data") or {}).get("token"))
        self.record("TC-PT-007", "手机号登录-密码错误", ok,
                    "HTTP %s, code=%s, message=%s" % (r.status_code, b.get("code"), b.get("message")))

    def tc008(self):
        r = self.login(phone="abc")
        b = r.json()
        ok = (r.status_code == 200 and b.get("success") is False and b.get("code") == "BUSINESS_ERROR"
              and "用户未注册" in b.get("message", "") and not (b.get("data") or {}).get("token"))
        self.record("TC-PT-008", "手机号登录-非法手机号", ok,
                    "HTTP %s, code=%s, message=%s" % (r.status_code, b.get("code"), b.get("message")))

    # ---------- 性能用例 TC-PT-009 / 010 ----------
    def bench(self, cid, title, kind, method, path, body=None):
        print("\n[压测] %s %s：%s 并发 / 持续 %s 秒 ..." % (cid, title, self.users, self.duration))
        lat, err_samples = [], []
        lock = threading.Lock()
        total = fail = http5xx = 0
        deadline = time.time() + self.duration
        start = time.time()

        def worker():
            nonlocal total, fail, http5xx
            while time.time() < deadline:
                t0 = time.time()
                ok = False
                try:
                    if method == "POST":
                        r = requests.post(self.base + path, json=body, headers=self.headers, timeout=15)
                    else:
                        r = requests.get(self.base + path, headers=self.headers, timeout=15)
                    ms = (time.time() - t0) * 1000
                    if r.status_code >= 500:
                        with lock:
                            http5xx += 1
                    if r.status_code == 200:
                        try:
                            ok = r.json().get("success") is True
                        except Exception:
                            ok = False
                    with lock:
                        lat.append(ms)
                        if not ok and len(err_samples) < 3:
                            err_samples.append(r.text[:120])
                except Exception as e:
                    with lock:
                        if len(err_samples) < 3:
                            err_samples.append(repr(e))
                with lock:
                    total += 1
                    if not ok:
                        fail += 1

        threads = [threading.Thread(target=worker) for _ in range(self.users)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.time() - start

        n = len(lat)
        p95 = sorted(lat)[min(n - 1, math.ceil(0.95 * n) - 1)] if n else 0
        avg = sum(lat) / n if n else 0
        tps = total / elapsed if elapsed else 0
        err_rate = fail / total if total else 1.0
        th = THRESHOLD[kind]
        smoke = self.duration < 300
        passed = (total > 0 and p95 <= th["p95"] and tps >= th["tps"]
                  and err_rate == 0 and http5xx == 0)
        metrics = {
            "并发用户": self.users, "实际时长s": round(elapsed, 1), "总请求数": total,
            "TPS": round(tps, 2), "平均响应ms": round(avg, 1), "P95ms": round(p95, 1),
            "失败数": fail, "错误率": "%.2f%%" % (err_rate * 100), "5xx数": http5xx,
            "P95阈值ms": th["p95"], "TPS阈值": th["tps"],
        }
        note = []
        if smoke:
            note.append("实际仅 %ss（用例要求 300s），为冒烟数据，不能替代 5 分钟稳定性结论" % self.duration)
        if err_samples:
            note.append("失败样例：" + " | ".join(err_samples))
        self.record(cid, title, passed,
                    "总请求=%s, TPS=%.2f, P95=%.1fms, 错误率=%.2f%%, 5xx=%s"
                    % (total, tps, p95, err_rate * 100, http5xx),
                    metrics=metrics, note="；".join(note))

    # ---------- 主流程 ----------
    def run(self):
        print("=" * 72)
        print("造口系统 TC-PT 用例执行 ｜ 目标 %s ｜ %s"
              % (self.base, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        print("并发=%s，每条性能用例时长=%ss（<300s 为冒烟）" % (self.users, self.duration))
        print("=" * 72)

        try:
            self.get("/noauth/ddlist", timeout=8)
        except Exception as e:
            print("\n[阻塞] 无法连接后端 %s：%r" % (self.base, e))
            print("请先启动后端（本机为 D:\\261221\\123\\visit_system\\start.bat，端口 8090）后重试。")
            return None

        func_cases = [
            ("TC-PT-001", "医院下拉列表-正常调用", self.tc001),
            ("TC-PT-002", "手机号登录-正常调用", self.tc002),
            ("TC-PT-003", "用户信息查询-正常调用", self.tc003),
            ("TC-PT-004", "用户信息查询-未携带 token", self.tc004),
            ("TC-PT-005", "用户信息查询-无效 token", self.tc005),
            ("TC-PT-006", "手机号登录-缺少密码", self.tc006),
            ("TC-PT-007", "手机号登录-密码错误", self.tc007),
            ("TC-PT-008", "手机号登录-非法手机号", self.tc008),
        ]
        for cid, title, fn in func_cases:
            try:
                fn()
            except Exception as e:
                self.record(cid, title, False, "执行异常: %r" % e)

        self.bench("TC-PT-009", "手机号登录-性能基准", "login", "POST",
                   "/baseUserInfo/login",
                   {"loginType": LOGIN_TYPE, "phoneNumber": PHONE, "password": PASSWORD})
        self.bench("TC-PT-010", "医院下拉列表-性能基准", "ddlist", "GET", "/noauth/ddlist")

        return self.build_report()

    def build_report(self):
        passed = sum(1 for x in self.results if x["status"] == "通过")
        failed = len(self.results) - passed
        print("\n" + "=" * 72)
        print("执行完成：%s 通过 / %s 失败，共 %s 条" % (passed, failed, len(self.results)))
        print("=" * 72)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.dirname(os.path.abspath(__file__))
        json_path = os.path.join(out_dir, "执行结果_%s.json" % stamp)
        md_path = os.path.join(out_dir, "执行报告_%s.md" % stamp)

        with open(json_path, "w", encoding="utf-8") as f:
            json.dump({
                "project": "造口访问系统", "baseUrl": self.base,
                "users": self.users, "perfDuration": self.duration,
                "executedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "summary": {"total": len(self.results), "passed": passed, "failed": failed},
                "results": self.results,
            }, f, ensure_ascii=False, indent=2)

        lines = [
            "# 造口访问系统 TC-PT 用例执行报告",
            "",
            "- 执行人：249970944 杨学文",
            "- 执行时间：%s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "- 后端地址：`%s`（本机实际端口 8090；课程文档为 8080）" % self.base,
            "- 性能设置：%s 并发，每条持续 %s 秒%s"
            % (self.users, self.duration,
               "（冒烟，未满 300 秒）" if self.duration < 300 else "（满足 5 分钟）"),
            "- 汇总：**%s 通过 / %s 失败 / 共 %s 条**" % (passed, failed, len(self.results)),
            "",
            "| 编号 | 用例 | 结果 | 实际结果 | 备注 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for x in self.results:
            note = x["note"].replace("|", "/").replace("\n", " ")
            actual = x["actual"].replace("|", "/")
            lines.append("| %s | %s | %s | %s | %s |"
                         % (x["id"], x["title"], x["status"], actual, note))

        lines += ["", "## 性能指标明细", ""]
        for x in self.results:
            if x["metrics"]:
                lines += ["### %s %s（%s）" % (x["id"], x["title"], x["status"]), "",
                          "| 指标 | 值 |", "| --- | --- |"]
                for k, v in x["metrics"].items():
                    lines.append("| %s | %s |" % (k, v))
                if x["note"]:
                    lines += ["", "> %s" % x["note"]]
                lines.append("")

        lines += [
            "## 说明",
            "",
            "1. 本报告由 `run_perf_cases.py` 对运行中的后端真实发请求生成，功能用例实际响应见上表。",
            "2. 冒烟时长下的 P95/TPS 只反映短时间表现；正式结论需按 `--perf-duration 300` 跑满 5 分钟。",
            "3. 本报告不替代 PyCharm 插件中的用例执行签名；插件状态与缺陷提单仍按课程流程操作。",
        ]
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        print("JSON：%s" % json_path)
        print("报告：%s" % md_path)
        return {"json": json_path, "md": md_path, "passed": passed, "failed": failed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8090")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--perf-duration", type=int, default=15,
                    help="每条性能用例持续秒数，默认 15 秒冒烟；正式按用例要求设 300")
    args = ap.parse_args()
    info = Runner(args.base_url, args.users, args.perf_duration).run()
    if info is None:
        sys.exit(2)
    sys.exit(0 if info["failed"] == 0 else 1)


if __name__ == "__main__":
    main()
