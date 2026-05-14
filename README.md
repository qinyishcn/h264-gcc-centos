# H.264 + GCC Video Transmission System (CentOS/RHEL)

基于 GStreamer 的 H.264 视频传输系统，集成 Google Congestion Control (GCC) 拥塞控制算法。适配 CentOS/RHEL 生态系统。

## 🎯 项目简介

本项目实现了一个完整的实时视频传输系统，包含：

- **H.264 编解码**：使用 x264enc 进行低延迟编码，avdec_h264 解码
- **RTP 传输**：通过 UDP 承载 RTP 视频流
- **GCC 拥塞控制**：基于延迟梯度的带宽估计 + AIMD 速率控制
- **动态码率调整**：根据网络状况实时调整编码器码率

### 核心算法

GCC (Google Congestion Control) 是 WebRTC 中使用的拥塞控制算法，基于 RFC 8298：

1. **延迟梯度检测**：通过 Kalman 滤波器平滑包间延迟差，检测网络过载/欠载
2. **状态机**：HOLD → INCREASE (AIMD) / DECREASE (乘性降)
3. **丢包检测**：辅助判断网络质量

```
Network Condition    →  Delay Gradient  →  Overuse Detector  →  Rate Control
                                                         ↓
                                              DECREASE (×0.85)
                                              INCREASE (+step)
                                              HOLD (保持)
```

## 📁 项目结构

```
h264-gcc-centos/
├── gcc_controller.py     # GCC 拥塞控制算法实现
├── sender.py             # GStreamer 视频发送端
├── receiver.py           # GStreamer 视频接收端
├── demo.py               # 完整演示（发送+接收+GCC控制）
├── test.py               # 单元测试
├── test_integration.py   # 集成测试
├── utils.py              # 工具函数
├── install.sh            # CentOS/RHEL 安装脚本
├── Dockerfile            # Docker 验证环境
└── README.md             # 本文件
```

### 关于测试视频

本项目使用 GStreamer 内置的 `videotestsrc` 元素作为视频源，**无需外部视频文件**。`videotestsrc` 会实时生成测试图案（如弹球动画 `pattern=ball`、颜色条等），适合用于测试编解码和传输管线。

如需使用真实视频，修改 sender.py 中的 `--source` 参数指向视频文件路径即可。

## 🚀 快速开始

### 环境要求

- CentOS 7/8/9, RHEL 7+, Rocky Linux, AlmaLinux
- Python 3.6+
- GStreamer 1.10+ 及插件

### 安装依赖

**方式一：一键安装脚本**
```bash
chmod +x install.sh && sudo ./install.sh
```

**方式二：手动安装（CentOS 8/9）**
```bash
# 启用 EPEL 和 PowerTools/CRB
sudo dnf install -y epel-release
sudo dnf config-manager --set-enabled crb  # CentOS 9
# sudo dnf config-manager --set-enabled PowerTools  # CentOS 8

# 安装 GStreamer
sudo dnf install -y \
    gstreamer1 \
    gstreamer1-plugins-base \
    gstreamer1-plugins-good \
    gstreamer1-plugins-bad-free \
    gstreamer1-plugins-ugly-free \
    gstreamer1-libav

# 安装 Python 绑定
sudo dnf install -y \
    python3 \
    python3-gobject \
    gobject-introspection-devel
```

**方式三：手动安装（CentOS 7）**
```bash
sudo yum install -y epel-release
sudo yum install -y \
    gstreamer1 \
    gstreamer1-plugins-base \
    gstreamer1-plugins-good \
    gstreamer1-plugins-bad-free \
    gstreamer1-plugins-ugly-free \
    gstreamer1-libav \
    python3 \
    python3-gobject
```

**方式四：Docker 验证**
```bash
# 构建 CentOS 9 验证环境
docker build -t h264-gcc-centos .

# 运行测试
docker run --rm h264-gcc-centos

# 运行 demo（需要额外权限处理网络）
docker run --rm -it h264-gcc-centos python3 demo.py --duration 15
```

### 验证安装

```bash
# 检查 GStreamer 元素
gst-inspect-1.0 x264enc        # H.264 编码器
gst-inspect-1.0 avdec_h264     # H.264 解码器
gst-inspect-1.0 rtpbin         # RTP 管理
gst-inspect-1.0 udpsink        # UDP 发送

# 检查 Python 绑定
python3 -c "import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; print('OK')"
```

### 运行 Demo

```bash
# 完整演示（20秒，模拟网络拥塞+恢复）
# 使用 GStreamer 内置测试源（videotestsrc），无需外部视频文件
python3 demo.py --duration 20

# 自定义参数
python3 demo.py \
    --duration 30 \
    --bitrate 3000 \
    --min-bitrate 500 \
    --max-bitrate 10000 \
    --gradient-threshold 0.4 \
    --hold-threshold 0.15
```

### 分别运行 Sender / Receiver

```bash
# 终端 1：启动接收端
python3 receiver.py --output display --rtp-port 5004

# 终端 2：启动发送端
python3 sender.py --source test --bitrate 2000 --host 127.0.0.1 --rtp-port 5004
```

### 运行测试

```bash
python3 test.py            # 单元测试
python3 test_integration.py  # 集成测试
```

## 📖 代码说明

### gcc_controller.py — GCC 拥塞控制

核心类：`GCCCongestionControl`

```python
from gcc_controller import GCCCongestionControl, TransportCCFeedback

# 初始化控制器
gcc = GCCCongestionControl(
    initial_bitrate_kbps=2000,   # 初始码率
    min_bitrate_kbps=200,        # 最低码率
    max_bitrate_kbps=8000,       # 最高码率
    gradient_threshold=0.4,      # 过载检测阈值
    hold_threshold=0.15,         # 保持状态阈值
)

# 处理反馈
feedback = TransportCCFeedback(
    feedback_count=50,
    packet_receipt_times={i: recv_time for ...},
    sender_sent_times={i: send_time for ...},
    sender_sent_counts={i: packet_size for ...},
)
new_bitrate = gcc.process_feedback(feedback)

# 获取状态
print(f"Bitrate: {gcc.get_bitrate()} kbps")
print(f"State: {gcc.get_state().value}")  # "hold" / "increase" / "decrease"
```

**算法流程：**

1. **延迟梯度计算**：对每对连续包，计算 `gradient = recv_diff - send_diff`
2. **Kalman 滤波**：平滑梯度序列，得到 `smoothing_slope`
3. **状态判断**：
   - `|slope| < hold_threshold` → HOLD
   - `slope > gradient_threshold` → DECREASE (过载)
   - `slope < -gradient_threshold` → INCREASE (欠载)
4. **码率调整**：
   - DECREASE: `bitrate ×= md_factor` (默认 ×0.85)
   - INCREASE: `bitrate += ai_step` (默认 +50 kbps)

### sender.py — 视频发送端

```python
from sender import GCCSender

sender = GCCSender(args, gcc_controller, sim_network)
sender.start()

# 动态调整码率（由 GCC 控制器调用）
sender.adjust_bitrate(new_bitrate_kbps)
```

**GStreamer 管线：**
```
videotestsrc → videoconvert → x264enc → h264parse → rtph264pay → udpsink
```

### receiver.py — 视频接收端

```python
from receiver import GCCReceiver

receiver = GCCReceiver(args)
receiver.start()

# 获取统计信息
stats = receiver.get_stats()
```

**GStreamer 管线：**
```
udpsrc → rtph264depay → h264parse → avdec_h264 → videoconvert → fakesink/autovideosink
```

### demo.py — 完整演示

模拟网络拥塞场景，展示 GCC 控制行为：

| 阶段 | 时段 | 网络状况 | GCC 行为 |
|------|------|----------|----------|
| Stable | 0-5s | 10ms delay, 0% loss | 保持码率 |
| Congestion | 5-10s | 10→90ms delay, 0→8% loss | 乘性降码率 |
| Recovery | 10-15s | 90→10ms delay, 8→0% loss | 加性增码率 |
| Stable | 15-20s | 10ms delay, 0% loss | 继续增长 |

## 🔧 参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--bitrate` | 2000 | 初始编码码率 (kbps) |
| `--min-bitrate` | 200 | 最低码率限制 |
| `--max-bitrate` | 8000 | 最高码率限制 |
| `--duration` | 20 | 演示时长 (秒) |
| `--host` | 127.0.0.1 | 目标主机 |
| `--rtp-port` | 5004 | RTP 端口 |
| `--gradient-threshold` | 0.4 | 过载检测阈值 |
| `--hold-threshold` | 0.15 | 保持状态阈值 |
| `--encoder-preset` | ultrafast | x264 编码速度 |
| `--test-pattern` | ball | 测试源图案 |

## 🐳 Docker 验证

本项目提供 Dockerfile 用于快速验证 CentOS 兼容性：

```bash
# 构建（基于 CentOS Stream 9）
docker build -t h264-gcc-centos .

# 运行单元测试
docker run --rm h264-gcc-centos

# 运行 demo
docker run --rm -it h264-gcc-centos python3 demo.py --duration 15

# 进入容器调试
docker run --rm -it h264-gcc-centos /bin/bash
```

## ⚠️ CentOS 特别说明

### CentOS 7 注意事项
- GStreamer 版本可能较旧（1.10.x），部分功能可能受限
- Python 3 需要从 EPEL 或 SCL 安装
- 建议升级到 CentOS 8/9 或 Rocky Linux 以获得更好的 GStreamer 支持

### x264 支持
- CentOS 默认仓库可能不包含 x264 编码器
- 需要启用 RPM Fusion 仓库：
  ```bash
  sudo dnf install -y https://download1.rpmfusion.org/free/el/rpmfusion-free-release-$(rpm -E %rhel).noarch.rpm
  sudo dnf install -y gstreamer1-plugins-ugly
  ```

### 防火墙
如需跨机器传输，开放 RTP/RTCP 端口：
```bash
sudo firewall-cmd --permanent --add-port=5004-5007/udp
sudo firewall-cmd --reload
```

## 🧪 测试验证

- ✅ GCC 控制器：稳定→拥塞→恢复 全 cycle 验证
- ✅ GStreamer 元素：x264enc, avdec_h264, rtpbin, udpsink/src 等 11 个关键元素
- ✅ 集成测试：发送+接收管线正常运行，帧率 ~30fps
- ✅ Docker 验证：CentOS Stream 9 环境下编译通过

## 📚 参考文献

- [RFC 8298] - Google Congestion Control for Real-time Web Communication
- [WebRTC GCC] - Google Congestion Control algorithm
- [GStreamer Documentation] - https://gstreamer.freedesktop.org/
- [CentOS GStreamer Wiki] - https://wiki.centos.org/HowTos/GStreamer

## 📄 License

MIT License
