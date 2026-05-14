#!/usr/bin/env python3
"""
H.264 + GCC Video Transmission Demo

Sender: videotestsrc → x264enc → RTP → UDP
Receiver: UDP → depayload → decode → fakesink
GCC Controller: adjusts encoder bitrate based on simulated network conditions
"""

import sys
import time
import signal
import argparse
import gi

gi.require_version('Gst', '1.0')
from gi.repository import Gst

Gst.init(None)

sys.path.insert(0, '.')
from gcc_controller import GCCCongestionControl, TransportCCFeedback


class SimulatedNetwork:
    """Simulates network delay and packet loss."""
    def __init__(self):
        self.delay_ms = 10.0
        self.loss_fraction = 0.0

    def set_condition(self, delay_ms, loss_fraction):
        self.delay_ms = delay_ms
        self.loss_fraction = loss_fraction


def get_phase(elapsed):
    if elapsed < 5: return "stable"
    elif elapsed < 10: return "congest"
    elif elapsed < 15: return "recovery"
    else: return "stable"


def update_network(elapsed, net):
    if elapsed < 5:
        net.set_condition(10, 0.0)
    elif elapsed < 10:
        p = (elapsed - 5) / 5
        net.set_condition(10 + p * 80, p * 0.08)
    elif elapsed < 15:
        p = (elapsed - 10) / 5
        net.set_condition(max(10, 90 - p * 80), max(0, 0.08 - p * 0.08))
    else:
        net.set_condition(10, 0.0)


def make_feedback(elapsed, net):
    """Create a TransportCCFeedback for the GCC controller.
    
    Key: GCC measures inter-arrival delay gradient.
    - Congestion: each packet arrives slightly LATER than previous → positive gradient
    - Recovery: each packet arrives slightly EARLIER than previous → negative gradient  
    - Stable: constant inter-arrival → zero gradient
    """
    n = 50
    base_send = (elapsed - 0.05) * 1000  # ms
    base_arrival = elapsed * 1000
    send_interval = 2.0  # ms between sends
    
    # Determine gradient direction from network trend
    # Use previous delay vs current delay to determine if we're
    # getting better or worse
    prev_delay = getattr(net, '_prev_delay_ms', 10.0)
    delay_change = net.delay_ms - prev_delay  # positive = worsening, negative = improving
    net._prev_delay_ms = net.delay_ms
    
    # gradient_per_packet: how much recv_diff differs from send_diff
    # Positive when congestion worsening, negative when improving, ~0 when stable
    gradient_per_packet = delay_change / 10.0  # scale factor
    
    send_times = {}
    recv_times = {}
    sizes = {}
    for i in range(n):
        st = base_send + i * send_interval
        # recv_diff = send_diff + gradient_per_packet
        # So recv_time[i] = recv_time[i-1] + send_interval + gradient_per_packet
        # Which means: recv_time[i] = base_arrival + i * (send_interval + gradient_per_packet)
        rt = base_arrival + i * (send_interval + gradient_per_packet)
        send_times[i] = st
        recv_times[i] = rt
        sizes[i] = 1400

    # Simulate some losses
    if net.loss_fraction > 0:
        import random
        random.seed(int(elapsed * 10))
        lost = [i for i in range(n) if random.random() < net.loss_fraction]
        for lid in lost:
            if lid in recv_times:
                del recv_times[lid]

    return TransportCCFeedback(
        feedback_count=n,
        packet_receipt_times=recv_times,
        sender_sent_times=send_times,
        sender_sent_counts=sizes,
    )


def main():
    parser = argparse.ArgumentParser(description='H.264 + GCC Video Demo')
    parser.add_argument('--duration', type=int, default=20)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--rtp-port', type=int, default=5004)
    parser.add_argument('--bitrate', type=int, default=2000)
    parser.add_argument('--min-bitrate', type=int, default=200)
    parser.add_argument('--max-bitrate', type=int, default=8000)
    parser.add_argument('--test-pattern', default='ball')
    parser.add_argument('--gradient-threshold', type=float, default=0.4)
    parser.add_argument('--hold-threshold', type=float, default=0.15)
    args = parser.parse_args()

    print("=" * 70)
    print("H.264 + GCC Video Transmission Demo")
    print("=" * 70)

    # ========== GCC Controller ==========
    gcc = GCCCongestionControl(
        initial_bitrate_kbps=args.bitrate,
        min_bitrate_kbps=args.min_bitrate,
        max_bitrate_kbps=args.max_bitrate,
        gradient_threshold=args.gradient_threshold,
        hold_threshold=args.hold_threshold,
    )
    sim_net = SimulatedNetwork()

    # ========== RECEIVER ==========
    print("📦 Building receiver...")
    rx = Gst.Pipeline.new('rx')

    rx_src = Gst.ElementFactory.make('udpsrc', 'rx_src')
    rx_src.set_property('port', args.rtp_port)
    rx_src.set_property('caps',
        Gst.caps_from_string('application/x-rtp,media=video,encoding-name=H264,clock-rate=90000'))

    rx_depay = Gst.ElementFactory.make('rtph264depay', 'rx_depay')
    rx_parser = Gst.ElementFactory.make('h264parse', 'rx_parser')
    rx_parser.set_property('config-interval', -1)
    rx_decoder = Gst.ElementFactory.make('avdec_h264', 'rx_decoder')
    rx_convert = Gst.ElementFactory.make('videoconvert', 'rx_convert')
    rx_sink = Gst.ElementFactory.make('fakesink', 'rx_sink')
    rx_sink.set_property('sync', False)
    rx_sink.set_property('silent', True)

    for e in [rx_src, rx_depay, rx_parser, rx_decoder, rx_convert, rx_sink]:
        rx.add(e)
    rx_src.link(rx_depay)
    rx_depay.link(rx_parser)
    rx_parser.link(rx_decoder)
    rx_decoder.link(rx_convert)
    rx_convert.link(rx_sink)

    # ========== SENDER ==========
    print("📦 Building sender...")
    tx = Gst.Pipeline.new('tx')

    tx_src = Gst.ElementFactory.make('videotestsrc', 'tx_src')
    tx_src.set_property('is-live', True)
    tx_src.set_property('pattern', args.test_pattern)

    tx_convert = Gst.ElementFactory.make('videoconvert', 'tx_convert')
    encoder = Gst.ElementFactory.make('x264enc', 'encoder')
    encoder.set_property('tune', 'zerolatency')
    encoder.set_property('speed-preset', 'ultrafast')
    encoder.set_property('bitrate', args.bitrate)
    encoder.set_property('key-int-max', 60)
    encoder.set_property('bframes', 0)
    encoder.set_property('threads', 2)
    encoder.set_property('byte-stream', True)
    encoder.set_property('aud', True)
    encoder.set_property('rc-lookahead', 0)

    tx_parser = Gst.ElementFactory.make('h264parse', 'tx_parser')
    tx_parser.set_property('config-interval', -1)

    tx_pay = Gst.ElementFactory.make('rtph264pay', 'tx_pay')
    tx_pay.set_property('pt', 96)
    tx_pay.set_property('mtu', 1400)
    tx_pay.set_property('config-interval', -1)

    tx_sink = Gst.ElementFactory.make('udpsink', 'tx_sink')
    tx_sink.set_property('host', args.host)
    tx_sink.set_property('port', args.rtp_port)
    tx_sink.set_property('sync', False)
    tx_sink.set_property('async', False)

    for e in [tx_src, tx_convert, encoder, tx_parser, tx_pay, tx_sink]:
        tx.add(e)
    tx_src.link(tx_convert)
    tx_convert.link(encoder)
    encoder.link(tx_parser)
    tx_parser.link(tx_pay)
    tx_pay.link(tx_sink)

    # ========== START ==========
    print("🚀 Starting pipelines...")
    rx.set_state(Gst.State.PLAYING)
    time.sleep(0.3)
    tx.set_state(Gst.State.PLAYING)
    print("✅ Both pipelines PLAYING\n")

    # ========== GCC CONTROL LOOP ==========
    print(f"📊 GCC Control Loop ({args.duration}s)")
    print("-" * 70)

    start = time.time()
    while time.time() - start < args.duration:
        time.sleep(0.5)
        elapsed = time.time() - start

        # Update simulated network
        update_network(elapsed, sim_net)

        # Generate simulated feedback
        feedback = make_feedback(elapsed, sim_net)

        # Run GCC step
        gcc.process_feedback(feedback)

        # Get current state
        bitrate = gcc.get_bitrate()
        state = gcc.get_state().value

        # Adjust encoder
        encoder.set_property('bitrate', bitrate)

        # Get RX stats
        try:
            stats = rx_sink.get_property('stats')
            rendered = stats.get_value('rendered') if stats else 0
        except:
            rendered = 0

        phase = get_phase(elapsed)
        print(
            f"  [{elapsed:5.1f}s] {phase:8s} "
            f"Bitrate: {bitrate:6d} kbps "
            f"State: {state:10s} "
            f"Loss: {sim_net.loss_fraction*100:5.1f}% "
            f"Delay: {sim_net.delay_ms:5.1f}ms "
            f"RX: {rendered} pkts"
        )

    # ========== STOP ==========
    print("-" * 70)
    tx.set_state(Gst.State.NULL)
    rx.set_state(Gst.State.NULL)

    # Final stats
    stats = gcc.get_stats()
    print("\n" + "=" * 70)
    print("📊 Final GCC Statistics")
    print("=" * 70)
    print(f"  Total steps:      {stats.get('total_steps', 0)}")
    print(f"  Total increases:  {stats.get('total_increases', 0)}")
    print(f"  Total decreases:  {stats.get('total_decreases', 0)}")
    print(f"  Final bitrate:    {stats.get('current_bitrate_kbps', gcc.get_bitrate())} kbps")
    print(f"  Final state:      {stats.get('state', gcc.get_state().value)}")
    print("=" * 70)
    print("✅ Demo complete!")


if __name__ == '__main__':
    signal.signal(signal.SIGINT, lambda s, f: sys.exit(0))
    main()
