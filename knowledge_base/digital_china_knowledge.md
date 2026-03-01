# 神州数码网络设备常见故障知识库
# 适用于：CS6200-2800Pro 交换机、DCR-2855 路由器、DCWS6028 无线控制器

## 故障类型：Interface Link Down（接口链路断开）

### 告警含义
Zabbix 检测到交换机/路由器的某个以太网接口物理链路中断。可能是物理层故障或配置问题。

### 可能原因
1. 网线物理损坏或接触不良
2. 对端设备关机或重启
3. 接口被手动 shutdown
4. SFP 光模块故障或未插紧
5. 速率/双工协商失败导致 down
6. 端口安全策略触发自动关闭

### 排查步骤（神州数码 CS6200-2800Pro）
```
# 查看接口状态
show interface ethernet1/0/3

# 查看接口详细信息
show interface ethernet1/0/3 counters

# 查看日志
show logging | include Ethernet1/0/3

# 查看端口安全状态
show port-security interface ethernet1/0/3

# 查看 SFP 模块信息（如果是光口）
show transceiver interface ethernet1/0/3
```

### 解决方案
```
# 方法1：尝试重启接口
interface ethernet1/0/3
  shutdown
  no shutdown
  exit

# 方法2：手动指定速率和双工
interface ethernet1/0/3
  speed 1000
  duplex full
  no shutdown
  exit

# 方法3：如果是端口安全触发
interface ethernet1/0/3
  no port-security
  no shutdown
  exit
```

### 预防措施
- 定期检查网线和光模块的物理状态
- 配置端口自动恢复：`errdisable recovery cause all`

---

## 故障类型：Interface Half-Duplex（接口半双工）

### 告警含义
接口当前工作在半双工模式，会导致网络性能严重下降，产生大量冲突和重传。

### 可能原因
1. 两端设备双工协商不一致（Duplex Mismatch）
2. 对端设备强制设置为半双工
3. 老旧设备不支持全双工
4. 自动协商过程中的异常

### 排查步骤
```
# 查看当前接口双工状态
show interface ethernet1/0/13

# 查看错误计数
show interface ethernet1/0/13 counters errors

# 查看对端设备（如果支持 CDP/LLDP）
show lldp neighbors detail
show cdp neighbors ethernet1/0/13 detail
```

### 解决方案
```
# 强制设置为全双工（推荐服务器/上联口）
interface ethernet1/0/13
  duplex full
  speed 1000
  exit

# 如果需要自动协商
interface ethernet1/0/13
  duplex auto
  speed auto
  exit

# 保存配置
write memory
```

---

## 故障类型：Linux 软件包数量变化（Number of installed packages has changed）

### 告警含义
Zabbix 检测到 Linux 系统上已安装软件包数量发生变化，可能是有人安装/卸载了软件包。

### 排查步骤
```bash
# 查看最近安装/卸载的软件包（Rocky Linux 9）
dnf history list
dnf history info last

# 查看具体变更内容
dnf history info 1

# 查看已安装包列表
rpm -qa --queryformat '%{INSTALLTIME} %{NAME}-%{VERSION}\n' | sort -n | tail -20

# 检查是否有可疑进程
ps aux | grep -v "^USER"
netstat -tlnp
ss -tlnp
```

### 安全检查
```bash
# 检查最近登录记录
last -n 20
lastlog | grep -v "Never"

# 检查 sudo 使用记录
grep -i "sudo" /var/log/secure | tail -20

# 检查 dnf/rpm 日志
cat /var/log/dnf.log | grep -E "(Install|Remove)" | tail -20
```

### 解决方案
如果是计划内的变更，在 Zabbix 告警确认后关闭即可。如果是未经授权的安装，应立即调查并排查安全问题。

---

## 故障类型：主机不可达（ICMP Ping Failed）

### 排查步骤（从 Zabbix 服务器执行）
```bash
# 基本连通性测试
ping -c 4 <目标IP>

# 路由追踪
traceroute <目标IP>

# 检查 ARP 表（交换机）
show arp | include <目标IP>

# 检查 MAC 地址表
show mac address-table | include <MAC地址>
```

### 解决方案
1. 检查设备是否掉电
2. 检查上联交换机端口状态
3. 检查 VLAN 配置是否正确
4. 检查防火墙/ACL 是否拦截 ICMP

---

## 故障类型：CPU 利用率过高

### 排查步骤（Linux 服务器）
```bash
# 查看 CPU 使用情况
top -bn1 | head -20
htop

# 查看占用 CPU 最高的进程
ps aux --sort=-%cpu | head -10

# 查看系统负载历史
sar -u 1 5

# 查看中断统计
cat /proc/interrupts
```

### 解决方案
```bash
# 找到异常进程并分析
strace -p <PID>

# 如果是 Zombie 进程
# 找到父进程并重启
ps -ef | grep Z

# 临时降低进程优先级
renice +10 <PID>
```

---

## 故障类型：磁盘空间不足

### 排查步骤
```bash
# 查看磁盘使用
df -h

# 找出占用最大的目录
du -sh /* 2>/dev/null | sort -rh | head -10
du -sh /var/log/* | sort -rh | head -10

# 查找大文件
find / -type f -size +100M 2>/dev/null | xargs ls -lh
```

### 解决方案
```bash
# 清理 systemd 日志（Rocky Linux）
journalctl --vacuum-size=500M
journalctl --vacuum-time=7d

# 清理 dnf 缓存
dnf clean all

# 清理旧日志
find /var/log -name "*.gz" -mtime +30 -delete
find /var/log -name "*.log" -mtime +30 -delete

# 清理 tmp
rm -rf /tmp/*
```

---

## 神州数码设备通用配置命令参考

### CS6200-2800Pro 交换机
```
# 查看版本信息
show version

# 查看所有接口状态
show interface status

# 查看 VLAN 配置
show vlan

# 查看 STP 状态
show spanning-tree

# 保存配置
write memory
copy running-config startup-config
```

### DCR-2855 路由器
```
# 查看路由表
show ip route

# 查看接口状态
show interface

# 查看 NAT 会话
show ip nat translations

# 查看 BGP 状态（如有）
show ip bgp summary
```

### DCWS6028 无线控制器
```
# 查看 AP 状态
show wireless ap all
show wireless ap summary

# 查看客户端连接
show wireless client all

# 查看射频状态
show wireless radio all
```
