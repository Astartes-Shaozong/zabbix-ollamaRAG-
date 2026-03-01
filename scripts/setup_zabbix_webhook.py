#!/usr/bin/env python3
"""
八爪鱼AI运维平台2.0 - Zabbix Webhook 自动配置脚本
自动完成：
  1. 登录 Zabbix API
  2. 创建/更新 OpsAI 媒介类型（Webhook + 8个参数 + JS脚本）
  3. 获取 Admin 用户ID，绑定媒介
  4. 创建/更新触发器动作（自动调用 Webhook）
  5. 验证配置是否生效
"""

import sys
import json
import urllib.request
import urllib.error
import os
import socket

# ── 从环境变量或默认值读取配置 ──
ZABBIX_URL      = os.getenv("ZABBIX_URL", "http://192.168.200.13")
ZABBIX_USER     = os.getenv("ZABBIX_USER", "Admin")
ZABBIX_PASSWORD = os.getenv("ZABBIX_PASSWORD", "zabbix")
OPSAI_PORT      = os.getenv("OPSAI_PORT", "8000")

# OpsAI 运行在同一台服务器，自动获取本机 IP
def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "192.168.200.13"

OPSAI_HOST = os.getenv("OPSAI_HOST", get_local_ip())
WEBHOOK_URL = f"http://{OPSAI_HOST}:{OPSAI_PORT}/webhook/zabbix"

API_URL = f"{ZABBIX_URL}/api_jsonrpc.php"

# ── 颜色输出 ──
def green(s):  return f"\033[32m{s}\033[0m"
def yellow(s): return f"\033[33m{s}\033[0m"
def red(s):    return f"\033[31m{s}\033[0m"
def cyan(s):   return f"\033[36m{s}\033[0m"
def bold(s):   return f"\033[1m{s}\033[0m"

def log(msg):  print(f"  {green('✓')} {msg}")
def warn(msg): print(f"  {yellow('!')} {msg}")
def err(msg):  print(f"  {red('✗')} {msg}"); sys.exit(1)
def info(msg): print(f"  {cyan('→')} {msg}")
def step(msg): print(f"\n{cyan('━'*3)} {bold(msg)} {cyan('━'*3)}")

# ── JSON-RPC 请求 ──
def api_call(method, params, token=None):
    payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(API_URL, data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        err(f"无法连接 Zabbix API ({API_URL}): {e.reason}")
    if "error" in result:
        e = result["error"]
        raise RuntimeError(f"API [{method}] 错误 {e.get('code')}: {e.get('data', e.get('message',''))}")
    return result.get("result")

# ── Webhook JS 脚本 ──
WEBHOOK_SCRIPT = f"""var params = JSON.parse(value);
var req = new HttpRequest();
req.addHeader('Content-Type: application/json');
var resp = req.post(
  '{WEBHOOK_URL}',
  JSON.stringify(params)
);
if (req.getStatus() != 200) {{
  throw '八爪鱼AI运维平台 请求失败: ' + resp;
}}
return resp;"""

# ── 参数列表 ──
WEBHOOK_PARAMS = [
    {"name": "host",     "value": "{HOST.NAME}"},
    {"name": "host_ip",  "value": "{HOST.IP}"},
    {"name": "trigger",  "value": "{TRIGGER.NAME}"},
    {"name": "severity", "value": "{TRIGGER.SEVERITY}"},
    {"name": "value",    "value": "{ITEM.VALUE}"},
    {"name": "item_key", "value": "{ITEM.KEY}"},
    {"name": "event_id", "value": "{EVENT.ID}"},
    {"name": "status",   "value": "{TRIGGER.STATUS}"},
]

def main():
    print(f"""
{cyan('╔══════════════════════════════════════════════════════╗')}
{cyan('║')}  {bold('八爪鱼AI运维平台2.0 - Zabbix Webhook 自动配置')}        {cyan('║')}
{cyan('╠══════════════════════════════════════════════════════╣')}
{cyan('║')}  Zabbix  : {ZABBIX_URL:<43}{cyan('║')}
{cyan('║')}  用户    : {ZABBIX_USER:<43}{cyan('║')}
{cyan('║')}  Webhook : {WEBHOOK_URL:<43}{cyan('║')}
{cyan('╚══════════════════════════════════════════════════════╝')}
""")

    # ── Step 1: 登录 ──
    step("Step 1: 登录 Zabbix API")
    try:
        token = api_call("user.login", {"username": ZABBIX_USER, "password": ZABBIX_PASSWORD})
    except RuntimeError as e:
        err(f"登录失败: {e}\n  请确认用户名和密码，或检查 Zabbix 地址")
    log(f"登录成功，Token: {token[:16]}...")

    # ── Step 2: 创建/更新媒介类型 ──
    step("Step 2: 配置媒介类型 (OpsAI Webhook)")

    # 查找已有的同名媒介类型
    existing = api_call("mediatype.get", {
        "output": ["mediatypeid", "name"],
        "filter": {"name": "OpsAI"}
    }, token)

    mediatype_params = {
        "name": "OpsAI",
        "type": 4,           # 4 = Webhook
        "script": WEBHOOK_SCRIPT,
        "timeout": "30s",
        "parameters": WEBHOOK_PARAMS,
        "status": 0,         # 0 = 启用
        "description": "八爪鱼AI运维平台2.0 - 智能告警分析",
    }

    if existing:
        mtid = existing[0]["mediatypeid"]
        mediatype_params["mediatypeid"] = mtid
        api_call("mediatype.update", mediatype_params, token)
        log(f"媒介类型已更新 (ID: {mtid})")
    else:
        result = api_call("mediatype.create", mediatype_params, token)
        mtid = result["mediatypeids"][0]
        log(f"媒介类型已创建 (ID: {mtid})")

    log(f"  ├─ 类型: Webhook")
    log(f"  ├─ 超时: 30s")
    log(f"  ├─ 参数: {len(WEBHOOK_PARAMS)} 个 (host/trigger/severity 等)")
    log(f"  └─ 目标: {WEBHOOK_URL}")

    # ── Step 3: 给 Admin 用户绑定媒介 ──
    step("Step 3: 绑定媒介到用户")

    # 获取 Admin 用户 ID
    users = api_call("user.get", {
        "output": ["userid", "username"],
        "filter": {"username": ZABBIX_USER}
    }, token)
    if not users:
        warn(f"未找到用户 {ZABBIX_USER}，跳过媒介绑定")
    else:
        uid = users[0]["userid"]
        # 查询已有媒介，避免重复添加
        existing_media = api_call("user.get", {
            "output": ["userid"],
            "userids": [uid],
            "selectMedias": ["mediatypeid", "mediaid"]
        }, token)
        current_medias = existing_media[0].get("medias", []) if existing_media else []
        already_bound = any(str(m.get("mediatypeid")) == str(mtid) for m in current_medias)

        if already_bound:
            log(f"用户 {ZABBIX_USER} 已绑定 OpsAI 媒介，跳过")
        else:
            # 保留现有媒介，追加新媒介
            new_medias = current_medias + [{"mediatypeid": mtid, "sendto": ["ops-ai"], "active": 0, "severity": 63, "period": "1-7,00:00-24:00"}]
            api_call("user.update", {"userid": uid, "medias": new_medias}, token)
            log(f"已将 OpsAI 媒介绑定到用户 {ZABBIX_USER} (UID: {uid})")

    # ── Step 4: 创建/更新触发器动作 ──
    step("Step 4: 配置触发器动作 (自动告警处理)")

    ACTION_NAME = "八爪鱼AI运维 - 自动分析告警"

    # 查找已有同名动作
    existing_actions = api_call("action.get", {
        "output": ["actionid", "name"],
        "filter": {"name": ACTION_NAME},
        "eventsource": 0   # 0 = trigger events
    }, token)

    # 获取 Admin userid（用于操作配置）
    users2 = api_call("user.get", {"output": ["userid"], "filter": {"username": ZABBIX_USER}}, token)
    uid2 = users2[0]["userid"] if users2 else "1"

    action_params = {
        "name": ACTION_NAME,
        "eventsource": 0,
        "status": 0,        # 0 = 启用
        "esc_period": "1h",
        # Zabbix 7.x filter 条件：conditiontype=5 已被移除
        # 使用 conditiontype=4 (触发器严重级别 >= 信息) 捕获所有告警
        # 或直接 conditions=[] 表示无条件触发所有告警
        "filter": {
            "evaltype": 0,
            "conditions": []    # 无过滤条件 = 所有告警都触发
        },
        "operations": [
            {
                "operationtype": 0,   # 0 = 发送消息
                "esc_period": "0",
                "esc_step_from": 1,
                "esc_step_to": 1,
                "opmessage": {
                    "default_msg": 1,
                    "mediatypeid": mtid
                },
                "opmessage_grp": [],
                "opmessage_usr": [{"userid": uid2}]
            }
        ],
        "recovery_operations": [
            {
                "operationtype": 0,
                "opmessage": {
                    "default_msg": 1,
                    "mediatypeid": mtid
                },
                "opmessage_grp": [],
                "opmessage_usr": [{"userid": uid2}]
            }
        ],
        "pause_suppressed": 1,
    }

    if existing_actions:
        aid = existing_actions[0]["actionid"]
        action_params["actionid"] = aid
        api_call("action.update", action_params, token)
        log(f"触发器动作已更新 (ID: {aid})")
    else:
        result = api_call("action.create", action_params, token)
        aid = result["actionids"][0]
        log(f"触发器动作已创建 (ID: {aid})")

    log(f"  ├─ 动作名称: {ACTION_NAME}")
    log(f"  ├─ 触发条件: 所有 PROBLEM 级别告警")
    log(f"  ├─ 操作: 通过 OpsAI 媒介发送消息")
    log(f"  └─ 恢复动作: 同步通知恢复")

    # ── Step 5: 验证 ──
    step("Step 5: 验证配置")

    # 验证媒介类型可读
    mt_check = api_call("mediatype.get", {
        "output": ["name", "status", "type"],
        "mediatypeids": [mtid]
    }, token)
    if mt_check and mt_check[0]["status"] == "0":
        log(f"媒介类型状态: ✅ 已启用")
    else:
        warn("媒介类型状态异常，请手动在 Zabbix 界面检查")

    # 验证动作可读
    ac_check = api_call("action.get", {
        "output": ["name", "status"],
        "actionids": [aid]
    }, token)
    if ac_check and ac_check[0]["status"] == "0":
        log(f"触发器动作状态: ✅ 已启用")
    else:
        warn("触发器动作状态异常，请手动检查")

    # 登出
    try:
        api_call("user.logout", {}, token)
    except:
        pass

    print(f"""
{cyan('╔══════════════════════════════════════════════════════╗')}
{cyan('║')}  {green('✅ Zabbix Webhook 配置完成！')}                          {cyan('║')}
{cyan('╠══════════════════════════════════════════════════════╣')}
{cyan('║')}  下次有告警时，Zabbix 将自动发送到八爪鱼AI分析       {cyan('║')}
{cyan('║')}                                                      {cyan('║')}
{cyan('║')}  手动测试命令：                                       {cyan('║')}
{cyan('║')}  curl -X POST http://localhost:{OPSAI_PORT}/webhook/zabbix \\  {cyan('║')}
{cyan('║')}    -H "Content-Type: application/json" \\             {cyan('║')}
{cyan('║')}    -d \'{{"host":"SW1","host_ip":"192.168.1.1",         {cyan('║')}
{cyan('║')}       "trigger":"Link down","severity":"Average",     {cyan('║')}
{cyan('║')}       "value":"down","item_key":"net.if","event_id":  {cyan('║')}
{cyan('║')}       "1","status":"PROBLEM"}}\'                        {cyan('║')}
{cyan('║')}                                                      {cyan('║')}
{cyan('║')}  查看分析结果：http://{OPSAI_HOST}:{OPSAI_PORT}              {cyan('║')}
{cyan('╚══════════════════════════════════════════════════════╝')}
""")

if __name__ == "__main__":
    main()
