# 神州数码网络设备运维知识库

## 一、Interface Link Down 告警

### 触发器名称
`Network Generic Device: Interface EthernetX/X/X(): Link down`

### 可能原因
1. 网线物理损坏或松动
2. 对端设备端口关闭或设备断电
3. 端口自协商失败（速率/双工不匹配）
4. 端口被手动 shutdown
5. STP/RSTP 端口处于 blocking 状态
6. 端口硬件故障

### 排查步骤（神州数码 CS6200-28P0）
```
# 登录交换机
telnet <交换机IP> 或 ssh admin@<交换机IP>

# 查看端口状态
show interface ethernet 1/0/3

# 查看端口详细信息
show interface ethernet 1/0/3 counters

# 查看MAC地址表
show mac-address-table interface ethernet 1/0/3

# 查看STP状态
show spanning-tree interface ethernet 1/0/3

# 查看端口错误统计
show interface ethernet 1/0/3 | include error
```

### 解决方案
```
# 方案1：重启端口（最常用）
configure terminal
interface ethernet 1/0/3
shutdown
no shutdown
exit

# 方案2：强制设置速率和双工（解决协商问题）
interface ethernet 1/0/3
speed 1000
duplex full
no shutdown
exit

# 方案3：清除端口错误计数
clear counters interface ethernet 1/0/3
```

### 注意事项
- Ethernet1/0/20 持续 Link Down 超过 1 个月，需现场检查物理线路或对端设备
- 多个端口同时 Link Down，检查交换机电源和上联链路

---

## 二、Interface Half-Duplex 告警

### 触发器名称
`Network Generic Device: Interface EthernetX/X/X(): In half-duplex mode`

### 原因分析
端口运行在半双工模式，通常因为：
1. 对端设备端口固定为半双工（如旧设备、IP摄像头）
2. 自协商与对端不一致

### 排查步骤
```
# 查看当前双工状态
show interface ethernet 1/0/13

# 查看协商结果
show interface ethernet 1/0/13 | include duplex
```

### 解决方案
```
configure terminal
interface ethernet 1/0/13

# 方案1：强制全双工（推荐）
duplex full
speed 100

# 方案2：若对端只支持半双工，则接受半双工并消除告警
# 在Zabbix中对该接口添加维护周期或调整触发器

exit
write memory
```

---

## 三、Linux 软件包数量变化告警

### 触发器名称
`Linux: Number of installed packages has been changed`

### 原因分析
1. 系统自动更新（yum-cron / dnf-automatic）
2. 管理员手动安装/卸载软件
3. 安全补丁推送
4. 未授权软件安装（需重点关注）

### 排查步骤（Rocky Linux 9.0）
```bash
# 查看最近安装/卸载的软件包
rpm -qa --last | head -20

# 查看 dnf 历史记录
dnf history list

# 查看具体变更详情
dnf history info <ID>

# 查看软件包数量
rpm -qa | wc -l

# 检查是否有异常进程
ps aux | grep -v grep | grep -E "yum|dnf|rpm"
```

### 解决方案
```bash
# 如果是正常变更，在Zabbix中确认告警即可
# 如果是未授权变更，执行以下操作：

# 1. 查找最近安装的可疑包
rpm -qa --last | head -30

# 2. 卸载可疑软件包
dnf remove <package_name>

# 3. 禁止自动更新（如需手动管理）
systemctl disable dnf-automatic
systemctl stop dnf-automatic

# 4. 检查计划任务
crontab -l
ls /etc/cron.d/
```

---

## 四、Zabbix Server 版本变更告警

### 触发器名称
`Zabbix server: Version has changed (new version: X.X.X)`

### 说明
这是正常的版本升级通知，不影响业务。

### 处理步骤
```bash
# 确认版本升级是否计划内
zabbix_server --version

# 检查服务状态
systemctl status zabbix-server

# 检查日志是否有异常
tail -100 /var/log/zabbix/zabbix_server.log | grep -i error

# 确认无误后在Zabbix中关闭告警
```

---

## 五、神州数码 DCR-2855 路由器常见告警

### 接口 Down
```
# 查看接口状态
show interface

# 查看路由表
show ip route

# 重启接口
configure terminal
interface GigabitEthernet 0/0
shutdown
no shutdown
exit
```

### BGP/OSPF邻居断开
```
# 查看OSPF邻居
show ip ospf neighbor

# 查看BGP邻居
show ip bgp summary

# 重置邻居
clear ip ospf process
```

---

## 六、神州数码 DCWS-6028 无线控制器常见告警

### AP 离线
```
# 查看AP状态
show wireless ap all

# 查看具体AP
show wireless ap <AP-MAC>

# 重置AP连接
wireless ap reset <AP-MAC>
```

### 无线用户异常掉线
```
# 查看在线用户
show wireless client all

# 查看SSID状态
show wireless ssid

# 查看RF信道
show wireless radio all
```
