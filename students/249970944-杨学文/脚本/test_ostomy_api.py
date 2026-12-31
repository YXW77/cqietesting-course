# -*- coding: utf-8 -*-
"""
造口访问系统 接口自动化测试脚本
对应《造口访问系统-接口文档与接口用例设计指导》中的 API001 ~ API003

作者：249970944 杨学文
运行前提：
    1. 造口系统后端 8080 已启动（实训文档中为双击 D:\\ostomy\\start.bat）
    2. 数据库存在可登录用户 15088889999 / 123456
运行命令：
    pip install -r requirements.txt
    pytest test_ostomy_api.py -v

说明：本系统即使业务失败，HTTP 状态码通常仍是 200，
     所以不能只判断状态码，要用 success、code、message、data 判断业务结果。
"""

import requests

# ============ 公共配置 ============
BASE_URL = "http://localhost:8080"

LOGIN_URL = BASE_URL + "/baseUserInfo/login"          # API001 登录
MY_INFO_URL = BASE_URL + "/baseUserInfo/getMyInfo"    # API002 查询当前用户信息
HOSPITAL_URL = BASE_URL + "/noauth/ddlist"            # API003 医院字典

PHONE = "15088889999"
PASSWORD = "123456"
LOGIN_TYPE = "010002"
TIMEOUT = 10

JSON_HEADERS = {"Content-Type": "application/json"}


def login(phone=PHONE, password=PASSWORD, login_type=LOGIN_TYPE):
    """调用登录接口，返回 response 对象。每个用例单独调用，互不影响。"""
    req_data = {
        "loginType": login_type,
        "phoneNumber": phone,
        "password": password,
    }
    return requests.post(
        LOGIN_URL,
        json=req_data,
        headers=JSON_HEADERS,
        timeout=TIMEOUT,
    )


# ============ API001 登录 ============
class TestAPI001Login:
    """POST /baseUserInfo/login"""

    def test_01_normal_login_success(self):
        """用户正常登录：success=true，返回非空 token、userId=1、role=005888"""
        resp = login()

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is True, body
        assert body.get("code") == "SUCCESS", body
        assert body.get("message") == "成功", body

        data = body.get("data") or {}
        assert data.get("token"), "登录成功但 token 为空：%s" % body
        # userId、role 后端可能返回数字也可能返回字符串，统一转成字符串比较
        assert str(data.get("userId")) == "1", body
        assert str(data.get("role")) == "005888", body

    def test_02_wrong_password_rejected(self):
        """密码错误：success=false，BUSINESS_ERROR，提示密码错误，不返回 token"""
        resp = login(password="wrong_pwd")

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is False, body
        assert body.get("code") == "BUSINESS_ERROR", body
        assert "密码错误" in body.get("message", ""), body
        assert not (body.get("data") or {}).get("token"), body

    def test_03_empty_phone_rejected(self):
        """手机号为空：success=false，BUSINESS_ERROR，提示用户未注册，不返回 token"""
        resp = login(phone="")

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is False, body
        assert body.get("code") == "BUSINESS_ERROR", body
        assert "用户未注册" in body.get("message", ""), body
        assert not (body.get("data") or {}).get("token"), body

    def test_04_invalid_login_type_rejected(self):
        """登录类型非法：success=false，UNKNOWN_ERROR，提示参数/未知异常，不返回 token"""
        resp = login(login_type="999999")

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is False, body
        assert body.get("code") == "UNKNOWN_ERROR", body
        # 文档与现场返回的标点可能略有差异，这里只校验关键文字
        message = body.get("message", "")
        assert ("参数错误" in message) or ("未知异常" in message), body
        assert not (body.get("data") or {}).get("token"), body


# ============ API002 用户信息查询 ============
class TestAPI002UserInfo:
    """GET /baseUserInfo/getMyInfo"""

    def test_01_get_my_info_with_valid_token(self):
        """携带有效 token 查询成功：data.name=admin、userId=1、headUrl 正确"""
        # 前置：先正常登录拿到 token
        login_body = login().json()
        token = login_body["data"]["token"]

        # 注意：本系统 Authorization 直接放 token，前面不加 Bearer
        headers = {
            "Content-Type": "application/json",
            "Authorization": token,
        }
        resp = requests.get(MY_INFO_URL, headers=headers, timeout=TIMEOUT)

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is True, body
        assert body.get("code") == "SUCCESS", body

        data = body.get("data") or {}
        assert data.get("name") == "admin", body
        assert str(data.get("userId")) == "1", body
        # headUrl 依赖实训数据库初始数据，若库中头像被改过，以实际数据为准调整
        assert data.get("headUrl") == "upload/header1.jpg", body

    def test_02_without_token_rejected(self):
        """不带 token：success=false，LOGIN_ERROR，提示 token 为空，无 data"""
        resp = requests.get(MY_INFO_URL, headers=JSON_HEADERS, timeout=TIMEOUT)

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is False, body
        assert body.get("code") == "LOGIN_ERROR", body
        assert "token为空" in body.get("message", ""), body
        assert not body.get("data"), body

    def test_03_with_invalid_token_rejected(self):
        """携带无效 token：success=false，LOGIN_ERROR，提示 token 失效，无 data"""
        headers = dict(JSON_HEADERS)
        headers["Authorization"] = "invalid_token_xxx"

        resp = requests.get(MY_INFO_URL, headers=headers, timeout=TIMEOUT)

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is False, body
        assert body.get("code") == "LOGIN_ERROR", body
        assert "token失效" in body.get("message", ""), body
        assert not body.get("data"), body


# ============ API003 医院字典 ============
class TestAPI003HospitalDict:
    """GET /noauth/ddlist（免登录）"""

    def test_01_get_hospital_list_without_login(self):
        """免登录获取医院下拉列表：data 为数组，含重庆医科大学附属第一医院，每项有 id、name"""
        resp = requests.get(HOSPITAL_URL, headers=JSON_HEADERS, timeout=TIMEOUT)

        assert resp.status_code == 200
        body = resp.json()

        assert body.get("success") is True, body
        assert body.get("code") == "SUCCESS", body

        data = body.get("data")
        assert isinstance(data, list), "data 不是数组：%s" % body
        assert len(data) > 0, "医院列表为空"

        names = []
        for item in data:
            assert "id" in item, "列表项缺少 id：%s" % item
            assert "name" in item, "列表项缺少 name：%s" % item
            names.append(str(item.get("name")))

        assert any("重庆医科大学附属第一医院" in name for name in names), names
